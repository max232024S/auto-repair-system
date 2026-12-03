"""Parts inventory: stock deduction, rollback, concurrency and historical prices."""
import threading
from decimal import Decimal

import mysql.connector
import pytest

import db
import models

OPEN_REPAIRS = (7, 8, 9)  # not invoiced in the seed data


def stock(part_id):
    return models.get_part(part_id)["stock_quantity"]


def line(repair_id, part_id):
    return next((p for p in models.repair_parts(repair_id) if p["part_id"] == part_id), None)


def test_using_a_part_reduces_stock_and_records_price():
    before = stock(3)  # Front Brake Pad Set, 85.00, stock 12
    models.add_part_to_repair(9, 3, 2)
    assert stock(3) == before - 2
    row = line(9, 3)
    assert row["quantity_used"] == 2
    assert row["unit_price_at_use"] == Decimal("85.00")
    assert row["line_total"] == Decimal("170.00")


def test_insufficient_stock_is_refused_and_nothing_changes():
    before = stock(12)  # Serpentine Belt, stock 2
    with pytest.raises(models.RuleError) as exc:
        models.add_part_to_repair(9, 12, before + 1)
    assert exc.value.field == "quantity"
    assert stock(12) == before
    assert line(9, 12) is None


def test_repeated_use_stops_at_zero():
    models.add_part_to_repair(9, 12, 1)
    models.add_part_to_repair(9, 12, 1)
    assert stock(12) == 0
    assert line(9, 12)["quantity_used"] == 2  # one line per part, quantities add up
    with pytest.raises(models.RuleError):
        models.add_part_to_repair(9, 12, 1)
    assert stock(12) == 0


def test_transaction_rolls_back_every_statement():
    """If anything fails mid-transaction, earlier statements are undone too."""
    before = stock(1)
    with pytest.raises(RuntimeError):
        with db.transaction() as cur:
            cur.execute("UPDATE part SET stock_quantity = stock_quantity - 5 WHERE part_id = 1")
            cur.execute("INSERT INTO repair_part (repair_id, part_id, quantity_used, unit_price_at_use) "
                        "VALUES (9, 1, 5, 32.99)")
            raise RuntimeError("simulated failure after both writes")
    assert stock(1) == before
    assert line(9, 1) is None


def test_failed_part_use_on_invoiced_repair_changes_nothing(sql):
    before = stock(1)
    with pytest.raises(models.RuleError):
        models.add_part_to_repair(1, 1, 1)  # repair 1 is invoiced
    assert stock(1) == before
    assert sql("SELECT quantity_used FROM repair_part WHERE repair_id = 1 AND part_id = 1")[0]["quantity_used"] == 1


def test_database_check_blocks_negative_stock():
    with pytest.raises(mysql.connector.Error) as exc:
        db.execute("UPDATE part SET stock_quantity = stock_quantity - 100 WHERE part_id = 12")
    assert exc.value.errno == 3819  # CHECK (stock_quantity >= 0)


def test_concurrent_use_never_oversells(sql):
    """Eight simultaneous requests for 1 unit each, with only 3 in stock:
    exactly 3 succeed and stock ends at 0, never below."""
    sql("UPDATE part SET stock_quantity = 3 WHERE part_id = 11")
    attempts = 8
    barrier = threading.Barrier(attempts)
    results = []
    lock = threading.Lock()

    def worker(i):
        barrier.wait()
        try:
            models.add_part_to_repair(OPEN_REPAIRS[i % 3], 11, 1)
            outcome = "ok"
        except models.RuleError:
            outcome = "refused"
        except mysql.connector.Error as err:  # a deadlock would show up here
            outcome = f"db error {err.errno}"
        with lock:
            results.append(outcome)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(attempts)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)

    assert results.count("ok") == 3, results
    assert results.count("refused") == attempts - 3, results
    assert stock(11) == 0
    used = sql("SELECT COALESCE(SUM(quantity_used), 0) AS n FROM repair_part "
               "WHERE part_id = 11 AND repair_id IN (7, 8, 9)")[0]["n"]
    assert used == 3


def test_price_change_does_not_alter_history():
    models.add_part_to_repair(9, 3, 1)  # charged 85.00
    part = models.get_part(3)
    models.update_part(3, {"part_name": part["part_name"], "unit_price": Decimal("99.99"),
                           "stock_quantity": part["stock_quantity"]})
    assert line(9, 3)["unit_price_at_use"] == Decimal("85.00")
    assert line(2, 3)["unit_price_at_use"] == Decimal("85.00")  # seeded history on repair 2
    # Using more of the same part on the same repair keeps the first price
    # (one line per part, see models.add_part_to_repair).
    models.add_part_to_repair(9, 3, 1)
    assert line(9, 3)["quantity_used"] == 2
    assert line(9, 3)["unit_price_at_use"] == Decimal("85.00")
    # A different repair is charged the new price.
    models.add_part_to_repair(8, 3, 1)
    assert line(8, 3)["unit_price_at_use"] == Decimal("99.99")


def test_removing_a_part_returns_stock():
    before = stock(6)
    models.add_part_to_repair(9, 6, 4)
    models.remove_part_from_repair(9, 6)
    assert stock(6) == before
    assert line(9, 6) is None
    with pytest.raises(models.RuleError):
        models.remove_part_from_repair(9, 6)


def test_restock_adds_to_stock():
    before = stock(12)
    models.restock_part(12, 10)
    assert stock(12) == before + 10


def test_used_part_cannot_be_deleted():
    with pytest.raises(mysql.connector.Error) as exc:
        models.delete_part(3)
    assert exc.value.errno == 1451


def test_unknown_part_is_refused():
    with pytest.raises(models.RuleError) as exc:
        models.add_part_to_repair(9, 9999, 1)
    assert exc.value.field == "part_id"


def test_stock_check_waits_for_other_transactions():
    """Deterministic version of the race: another transaction holds the part
    row and uses up the stock. add_part_to_repair must wait for it and then see
    the new stock (refusing cleanly), not act on a stale value it read earlier."""
    from tests.conftest import _admin_connection, TEST_DB

    other = _admin_connection(TEST_DB["database"])
    cur = other.cursor()
    other.start_transaction()
    cur.execute("SELECT stock_quantity FROM part WHERE part_id = 12 FOR UPDATE")  # stock 2
    cur.fetchall()

    outcome = {}

    def use_one():
        try:
            models.add_part_to_repair(9, 12, 1)
            outcome["result"] = "ok"
        except models.RuleError:
            outcome["result"] = "refused"
        except mysql.connector.Error as err:
            outcome["result"] = f"db error {err.errno}"

    thread = threading.Thread(target=use_one)
    thread.start()
    thread.join(timeout=1.0)
    assert thread.is_alive(), "add_part_to_repair did not wait for the row lock"

    cur.execute("UPDATE part SET stock_quantity = 0 WHERE part_id = 12")
    other.commit()
    thread.join(timeout=10)
    cur.close()
    other.close()

    assert outcome["result"] == "refused"
    assert stock(12) == 0
    assert line(9, 12) is None
