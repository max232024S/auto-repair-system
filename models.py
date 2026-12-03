"""SQL for each table, shared by the HTML pages (routes/*.py) and the JSON API (routes/api.py).

Functions take already-validated values (see validation.py). Two kinds of
errors come out of here:
- mysql.connector.Error: a constraint fired; turn it into a message with db.describe_error
- RuleError: a business rule that depends on current data (out of stock,
  repair already invoiced, ...); its message is ready to show the user
"""
from datetime import date

import db

LOW_STOCK_THRESHOLD = 5

# Total parts charge for a repair at the price paid at the time (not today's price).
_PARTS_TOTAL = """(SELECT COALESCE(SUM(rp.quantity_used * rp.unit_price_at_use), 0)
                   FROM repair_part AS rp WHERE rp.repair_id = ro.repair_id)"""


class RuleError(Exception):
    def __init__(self, message, field=None):
        super().__init__(message)
        self.message = message
        self.field = field


def _with_total(row):
    if row is not None:
        row["total_cost"] = row["labor_cost"] + row["parts_total"]
    return row


# ---------------------------------------------------------------- customers

def list_customers():
    return db.query(
        """SELECT c.customer_id, c.first_name, c.last_name, c.email, c.phone,
                  COUNT(v.vehicle_id) AS vehicle_count
           FROM customer AS c
           LEFT JOIN vehicle AS v ON v.customer_id = c.customer_id
           GROUP BY c.customer_id, c.first_name, c.last_name, c.email, c.phone
           ORDER BY c.last_name, c.first_name"""
    )


def get_customer(customer_id):
    return db.query(
        """SELECT customer_id, first_name, last_name, email, phone, created_at
           FROM customer WHERE customer_id = %s""",
        (customer_id,), one=True,
    )


def create_customer(v):
    return db.execute(
        """INSERT INTO customer (first_name, last_name, email, phone)
           VALUES (%s, %s, %s, %s)""",
        (v["first_name"], v["last_name"], v["email"], v["phone"]),
    )


def update_customer(customer_id, v):
    db.execute(
        """UPDATE customer
           SET first_name = %s, last_name = %s, email = %s, phone = %s
           WHERE customer_id = %s""",
        (v["first_name"], v["last_name"], v["email"], v["phone"], customer_id),
    )


def delete_customer(customer_id):
    db.execute("DELETE FROM customer WHERE customer_id = %s", (customer_id,))


def customer_options():
    """(value, label) pairs for an owner dropdown."""
    rows = db.query(
        "SELECT customer_id, first_name, last_name, email FROM customer ORDER BY last_name, first_name"
    )
    return [(r["customer_id"], f"{r['last_name']}, {r['first_name']} ({r['email']})") for r in rows]


# ----------------------------------------------------------------- vehicles

_VEHICLE_SELECT = """SELECT v.vehicle_id, v.customer_id, v.vin, v.make, v.model,
                            v.model_year, v.mileage, c.first_name, c.last_name
                     FROM vehicle AS v
                     JOIN customer AS c ON c.customer_id = v.customer_id"""


def list_vehicles(customer_id=None):
    if customer_id is not None:
        return db.query(
            _VEHICLE_SELECT + " WHERE v.customer_id = %s ORDER BY v.model_year DESC, v.vehicle_id",
            (customer_id,),
        )
    return db.query(_VEHICLE_SELECT + " ORDER BY c.last_name, c.first_name, v.model_year DESC")


def get_vehicle(vehicle_id):
    return db.query(_VEHICLE_SELECT + " WHERE v.vehicle_id = %s", (vehicle_id,), one=True)


def create_vehicle(v):
    return db.execute(
        """INSERT INTO vehicle (customer_id, vin, make, model, model_year, mileage)
           VALUES (%s, %s, %s, %s, %s, %s)""",
        (v["customer_id"], v["vin"], v["make"], v["model"], v["model_year"], v["mileage"]),
    )


def update_vehicle(vehicle_id, v):
    db.execute(
        """UPDATE vehicle
           SET customer_id = %s, vin = %s, make = %s, model = %s, model_year = %s, mileage = %s
           WHERE vehicle_id = %s""",
        (v["customer_id"], v["vin"], v["make"], v["model"], v["model_year"], v["mileage"], vehicle_id),
    )


def delete_vehicle(vehicle_id):
    db.execute("DELETE FROM vehicle WHERE vehicle_id = %s", (vehicle_id,))


def vehicle_options():
    """(value, label) pairs for a vehicle dropdown."""
    return [
        (r["vehicle_id"],
         f"{r['model_year']} {r['make']} {r['model']} ({r['vin']}) - {r['first_name']} {r['last_name']}")
        for r in list_vehicles()
    ]


# ------------------------------------------------------------- appointments

_APPOINTMENT_SELECT = """SELECT a.appointment_id, a.vehicle_id, a.scheduled_at, a.reason, a.status,
                                v.model_year, v.make, v.model,
                                c.customer_id, c.first_name, c.last_name, c.phone,
                                ro.repair_id
                         FROM appointment AS a
                         JOIN vehicle AS v ON v.vehicle_id = a.vehicle_id
                         JOIN customer AS c ON c.customer_id = v.customer_id
                         LEFT JOIN repair_order AS ro ON ro.appointment_id = a.appointment_id"""


def list_appointments(status=None, vehicle_id=None, upcoming=False, limit=None):
    where, params = [], []
    if status is not None:
        where.append("a.status = %s")
        params.append(status)
    if vehicle_id is not None:
        where.append("a.vehicle_id = %s")
        params.append(vehicle_id)
    if upcoming:
        where.append("a.status = 'Scheduled' AND a.scheduled_at >= NOW()")
    sql = _APPOINTMENT_SELECT
    if where:
        sql += " WHERE " + " AND ".join(where)
    # Upcoming: soonest first. Everything else: most recent first.
    sql += " ORDER BY a.scheduled_at" + ("" if upcoming else " DESC")
    if limit:
        sql += " LIMIT %s"
        params.append(limit)
    return db.query(sql, tuple(params))


def get_appointment(appointment_id):
    return db.query(_APPOINTMENT_SELECT + " WHERE a.appointment_id = %s", (appointment_id,), one=True)


def check_appointment_rules(v, appointment_id=None):
    """Once a repair order points at an appointment, the appointment must stay
    on that vehicle and can't be canceled."""
    errors = {}
    if not db.query("SELECT 1 FROM vehicle WHERE vehicle_id = %s", (v["vehicle_id"],), one=True):
        errors["vehicle_id"] = "That vehicle doesn't exist."
    if appointment_id is not None:
        repair = db.query(
            "SELECT repair_id, vehicle_id FROM repair_order WHERE appointment_id = %s",
            (appointment_id,), one=True,
        )
        if repair:
            if repair["vehicle_id"] != v["vehicle_id"]:
                errors["vehicle_id"] = (f"Repair order #{repair['repair_id']} uses this appointment, "
                                        "so its vehicle can't change.")
            if v["status"] == "Canceled":
                errors["status"] = (f"Repair order #{repair['repair_id']} uses this appointment, "
                                    "so it can't be canceled.")
    return errors


def create_appointment(v):
    return db.execute(
        "INSERT INTO appointment (vehicle_id, scheduled_at, reason, status) VALUES (%s, %s, %s, %s)",
        (v["vehicle_id"], v["scheduled_at"], v["reason"], v["status"]),
    )


def update_appointment(appointment_id, v):
    db.execute(
        """UPDATE appointment SET vehicle_id = %s, scheduled_at = %s, reason = %s, status = %s
           WHERE appointment_id = %s""",
        (v["vehicle_id"], v["scheduled_at"], v["reason"], v["status"], appointment_id),
    )


def cancel_appointment(appointment_id):
    with db.transaction() as cur:
        cur.execute(
            """SELECT a.status, ro.repair_id FROM appointment AS a
               LEFT JOIN repair_order AS ro ON ro.appointment_id = a.appointment_id
               WHERE a.appointment_id = %s FOR UPDATE""",
            (appointment_id,),
        )
        row = cur.fetchone()
        if row["repair_id"] is not None:
            raise RuleError(f"Repair order #{row['repair_id']} uses this appointment, so it can't be canceled.")
        if row["status"] != "Scheduled":
            raise RuleError(f"Only scheduled appointments can be canceled (this one is {row['status']}).")
        cur.execute("UPDATE appointment SET status = 'Canceled' WHERE appointment_id = %s", (appointment_id,))


def delete_appointment(appointment_id):
    db.execute("DELETE FROM appointment WHERE appointment_id = %s", (appointment_id,))


def appointment_options(current_repair_id=None):
    """Appointments a repair can be attached to: not canceled, and not already
    used by a different repair. Returns dicts so the form can filter by vehicle."""
    return db.query(
        """SELECT a.appointment_id, a.vehicle_id, a.scheduled_at, a.reason, a.status,
                  v.model_year, v.make, v.model
           FROM appointment AS a
           JOIN vehicle AS v ON v.vehicle_id = a.vehicle_id
           LEFT JOIN repair_order AS ro ON ro.appointment_id = a.appointment_id
           WHERE a.status <> 'Canceled'
             AND (ro.repair_id IS NULL OR ro.repair_id = %s)
           ORDER BY a.scheduled_at DESC""",
        (current_repair_id or 0,),
    )


# ---------------------------------------------------------------- mechanics

def list_mechanics():
    return db.query(
        """SELECT m.mechanic_id, m.first_name, m.last_name, m.specialty,
                  COALESCE(SUM(ro.status <> 'Completed'), 0) AS open_repairs,
                  COALESCE(SUM(ro.status = 'Completed'), 0) AS completed_repairs
           FROM mechanic AS m
           LEFT JOIN repair_order AS ro ON ro.mechanic_id = m.mechanic_id
           GROUP BY m.mechanic_id, m.first_name, m.last_name, m.specialty
           ORDER BY m.last_name, m.first_name"""
    )


def get_mechanic(mechanic_id):
    return db.query(
        "SELECT mechanic_id, first_name, last_name, specialty FROM mechanic WHERE mechanic_id = %s",
        (mechanic_id,), one=True,
    )


def create_mechanic(v):
    return db.execute(
        "INSERT INTO mechanic (first_name, last_name, specialty) VALUES (%s, %s, %s)",
        (v["first_name"], v["last_name"], v["specialty"]),
    )


def update_mechanic(mechanic_id, v):
    db.execute(
        "UPDATE mechanic SET first_name = %s, last_name = %s, specialty = %s WHERE mechanic_id = %s",
        (v["first_name"], v["last_name"], v["specialty"], mechanic_id),
    )


def delete_mechanic(mechanic_id):
    db.execute("DELETE FROM mechanic WHERE mechanic_id = %s", (mechanic_id,))


def mechanic_options():
    return [
        (r["mechanic_id"],
         f"{r['first_name']} {r['last_name']}" + (f" ({r['specialty']})" if r["specialty"] else ""))
        for r in db.query(
            "SELECT mechanic_id, first_name, last_name, specialty FROM mechanic ORDER BY last_name, first_name"
        )
    ]


# -------------------------------------------------------------------- parts

def list_parts(low_stock=False):
    sql = """SELECT p.part_id, p.part_name, p.unit_price, p.stock_quantity,
                    COALESCE(SUM(rp.quantity_used), 0) AS total_used
             FROM part AS p
             LEFT JOIN repair_part AS rp ON rp.part_id = p.part_id"""
    params = ()
    if low_stock:
        sql += " WHERE p.stock_quantity <= %s"
        params = (LOW_STOCK_THRESHOLD,)
    sql += " GROUP BY p.part_id, p.part_name, p.unit_price, p.stock_quantity ORDER BY p.part_name"
    return db.query(sql, params)


def get_part(part_id):
    return db.query(
        "SELECT part_id, part_name, unit_price, stock_quantity FROM part WHERE part_id = %s",
        (part_id,), one=True,
    )


def create_part(v):
    return db.execute(
        "INSERT INTO part (part_name, unit_price, stock_quantity) VALUES (%s, %s, %s)",
        (v["part_name"], v["unit_price"], v["stock_quantity"]),
    )


def update_part(part_id, v):
    # Changing unit_price only affects future use: past repairs keep unit_price_at_use.
    db.execute(
        "UPDATE part SET part_name = %s, unit_price = %s, stock_quantity = %s WHERE part_id = %s",
        (v["part_name"], v["unit_price"], v["stock_quantity"], part_id),
    )


def restock_part(part_id, quantity):
    # Single atomic UPDATE, so two people restocking at once can't lose a count.
    db.execute(
        "UPDATE part SET stock_quantity = stock_quantity + %s WHERE part_id = %s",
        (quantity, part_id),
    )


def delete_part(part_id):
    db.execute("DELETE FROM part WHERE part_id = %s", (part_id,))


def part_options():
    """Parts in stock, for the 'add part to repair' dropdown."""
    return db.query(
        """SELECT part_id, part_name, unit_price, stock_quantity FROM part
           WHERE stock_quantity > 0 ORDER BY part_name"""
    )


# ------------------------------------------------------------------ repairs

_REPAIR_SELECT = f"""SELECT ro.repair_id, ro.vehicle_id, ro.mechanic_id, ro.appointment_id,
                            ro.description, ro.status, ro.date_opened, ro.date_completed,
                            ro.labor_cost,
                            {_PARTS_TOTAL} AS parts_total,
                            v.model_year, v.make, v.model, v.vin,
                            c.customer_id, c.first_name, c.last_name, c.email, c.phone,
                            m.first_name AS mechanic_first_name, m.last_name AS mechanic_last_name,
                            i.invoice_id, i.payment_status
                     FROM repair_order AS ro
                     JOIN vehicle AS v ON v.vehicle_id = ro.vehicle_id
                     JOIN customer AS c ON c.customer_id = v.customer_id
                     JOIN mechanic AS m ON m.mechanic_id = ro.mechanic_id
                     LEFT JOIN invoice AS i ON i.repair_id = ro.repair_id"""


def list_repairs(status=None, vehicle_id=None, mechanic_id=None):
    where, params = [], []
    for column, value in (("ro.status", status), ("ro.vehicle_id", vehicle_id),
                          ("ro.mechanic_id", mechanic_id)):
        if value is not None:
            where.append(f"{column} = %s")
            params.append(value)
    sql = _REPAIR_SELECT
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY ro.date_opened DESC, ro.repair_id DESC"
    return [_with_total(r) for r in db.query(sql, tuple(params))]


def get_repair(repair_id):
    return _with_total(db.query(_REPAIR_SELECT + " WHERE ro.repair_id = %s", (repair_id,), one=True))


def repair_parts(repair_id):
    return db.query(
        """SELECT rp.part_id, p.part_name, rp.quantity_used, rp.unit_price_at_use,
                  rp.quantity_used * rp.unit_price_at_use AS line_total
           FROM repair_part AS rp
           JOIN part AS p ON p.part_id = rp.part_id
           WHERE rp.repair_id = %s
           ORDER BY p.part_name""",
        (repair_id,),
    )


def repair_invoice(repair_id):
    return db.query(
        "SELECT invoice_id, issue_date, payment_status FROM invoice WHERE repair_id = %s",
        (repair_id,), one=True,
    )


def check_repair_refs(v, repair_id=None):
    """Cross-table rules the foreign keys alone don't enforce.

    Returns {field: message}. Checked in Python so the user gets a specific
    message; the FKs and UNIQUE(appointment_id) still back this up.
    """
    errors = {}
    if repair_id is not None and repair_invoice(repair_id):
        # Changing labor, status or dates would silently change an issued invoice.
        return {"_form": "This repair order has been invoiced. Void the invoice before editing it."}
    if not db.query("SELECT 1 FROM vehicle WHERE vehicle_id = %s", (v["vehicle_id"],), one=True):
        errors["vehicle_id"] = "That vehicle doesn't exist."
    if not db.query("SELECT 1 FROM mechanic WHERE mechanic_id = %s", (v["mechanic_id"],), one=True):
        errors["mechanic_id"] = "That mechanic doesn't exist."

    appt = db.query(
        """SELECT a.vehicle_id, a.status, ro.repair_id AS used_by
           FROM appointment AS a
           LEFT JOIN repair_order AS ro ON ro.appointment_id = a.appointment_id
           WHERE a.appointment_id = %s""",
        (v["appointment_id"],), one=True,
    )
    if appt is None:
        errors["appointment_id"] = "That appointment doesn't exist."
    elif appt["vehicle_id"] != v["vehicle_id"]:
        errors["appointment_id"] = "That appointment is for a different vehicle."
    elif appt["status"] == "Canceled":
        errors["appointment_id"] = "That appointment was canceled."
    elif appt["used_by"] is not None and appt["used_by"] != repair_id:
        errors["appointment_id"] = f"That appointment already has repair order #{appt['used_by']}."
    return errors


def create_repair(v):
    """Open a repair order. The vehicle has arrived, so a still-Scheduled
    appointment is marked Completed in the same transaction."""
    with db.transaction() as cur:
        cur.execute(
            """INSERT INTO repair_order
               (vehicle_id, mechanic_id, appointment_id, description, status,
                date_opened, date_completed, labor_cost)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s)""",
            (v["vehicle_id"], v["mechanic_id"], v["appointment_id"], v["description"], v["status"],
             v["date_opened"], v["date_completed"], v["labor_cost"]),
        )
        new_id = cur.lastrowid
        cur.execute(
            "UPDATE appointment SET status = 'Completed' WHERE appointment_id = %s AND status = 'Scheduled'",
            (v["appointment_id"],),
        )
    return new_id


def update_repair(repair_id, v):
    # Re-check the invoice inside the transaction with the row locked:
    # create_invoice locks the same row, so an invoice can't be issued between
    # check_repair_refs() and this UPDATE and end up with a changed total.
    with db.transaction() as cur:
        _lock_uninvoiced_repair(cur, repair_id, "This repair order has been invoiced. "
                                                "Void the invoice before editing it.")
        cur.execute(
            """UPDATE repair_order
               SET vehicle_id = %s, mechanic_id = %s, appointment_id = %s, description = %s,
                   status = %s, date_opened = %s, date_completed = %s, labor_cost = %s
               WHERE repair_id = %s""",
            (v["vehicle_id"], v["mechanic_id"], v["appointment_id"], v["description"], v["status"],
             v["date_opened"], v["date_completed"], v["labor_cost"], repair_id),
        )


def delete_repair(repair_id):
    db.execute("DELETE FROM repair_order WHERE repair_id = %s", (repair_id,))


def _lock_repair_for_parts(cur, repair_id):
    _lock_uninvoiced_repair(cur, repair_id, "This repair order has been invoiced, so its parts can't change. "
                                            "Void the invoice first.")


def _lock_uninvoiced_repair(cur, repair_id, invoiced_message):
    """Lock the repair row and refuse changes once it's been invoiced."""
    cur.execute(
        """SELECT ro.repair_id, i.invoice_id FROM repair_order AS ro
           LEFT JOIN invoice AS i ON i.repair_id = ro.repair_id
           WHERE ro.repair_id = %s FOR UPDATE""",
        (repair_id,),
    )
    row = cur.fetchone()
    if row is None:
        raise RuleError("That repair order doesn't exist.")
    if row["invoice_id"] is not None:
        raise RuleError(invoiced_message)


def add_part_to_repair(repair_id, part_id, quantity):
    """Use `quantity` of a part on a repair: record it at today's price and take it
    out of stock, all-or-nothing. FOR UPDATE stops two people from using the
    last units at the same time.

    Adding more of a part already on the repair increases its quantity and keeps
    the price first charged (the key is (repair_id, part_id), so there is one line per part).
    """
    with db.transaction() as cur:
        _lock_repair_for_parts(cur, repair_id)
        cur.execute(
            "SELECT part_name, unit_price, stock_quantity FROM part WHERE part_id = %s FOR UPDATE",
            (part_id,),
        )
        part = cur.fetchone()
        if part is None:
            raise RuleError("That part doesn't exist.", field="part_id")
        if part["stock_quantity"] < quantity:
            raise RuleError(
                f"Only {part['stock_quantity']} {part['part_name']} in stock.", field="quantity"
            )
        cur.execute(
            """INSERT INTO repair_part (repair_id, part_id, quantity_used, unit_price_at_use)
               VALUES (%s, %s, %s, %s) AS new
               ON DUPLICATE KEY UPDATE quantity_used = repair_part.quantity_used + new.quantity_used""",
            (repair_id, part_id, quantity, part["unit_price"]),
        )
        cur.execute(
            "UPDATE part SET stock_quantity = stock_quantity - %s WHERE part_id = %s",
            (quantity, part_id),
        )


def remove_part_from_repair(repair_id, part_id):
    """Take a part line off a repair and put the units back in stock."""
    with db.transaction() as cur:
        _lock_repair_for_parts(cur, repair_id)
        cur.execute(
            "SELECT quantity_used FROM repair_part WHERE repair_id = %s AND part_id = %s FOR UPDATE",
            (repair_id, part_id),
        )
        line = cur.fetchone()
        if line is None:
            raise RuleError("That part isn't on this repair order.")
        cur.execute("DELETE FROM repair_part WHERE repair_id = %s AND part_id = %s", (repair_id, part_id))
        cur.execute(
            "UPDATE part SET stock_quantity = stock_quantity + %s WHERE part_id = %s",
            (line["quantity_used"], part_id),
        )


# ----------------------------------------------------------------- invoices

_INVOICE_SELECT = f"""SELECT i.invoice_id, i.repair_id, i.issue_date, i.payment_status,
                             ro.description, ro.labor_cost, {_PARTS_TOTAL} AS parts_total,
                             v.vehicle_id, v.model_year, v.make, v.model,
                             c.customer_id, c.first_name, c.last_name
                      FROM invoice AS i
                      JOIN repair_order AS ro ON ro.repair_id = i.repair_id
                      JOIN vehicle AS v ON v.vehicle_id = ro.vehicle_id
                      JOIN customer AS c ON c.customer_id = v.customer_id"""


def list_invoices(payment_status=None):
    sql, params = _INVOICE_SELECT, ()
    if payment_status is not None:
        sql += " WHERE i.payment_status = %s"
        params = (payment_status,)
    sql += " ORDER BY i.issue_date DESC, i.invoice_id DESC"
    return [_with_total(r) for r in db.query(sql, params)]


def get_invoice(invoice_id):
    return _with_total(db.query(_INVOICE_SELECT + " WHERE i.invoice_id = %s", (invoice_id,), one=True))


def create_invoice(repair_id):
    """Issue the invoice for a completed repair order, dated today."""
    with db.transaction() as cur:
        cur.execute("SELECT status FROM repair_order WHERE repair_id = %s FOR UPDATE", (repair_id,))
        repair = cur.fetchone()
        if repair is None:
            raise RuleError("That repair order doesn't exist.")
        if repair["status"] != "Completed":
            raise RuleError("Only completed repair orders can be invoiced.")
        cur.execute(
            "INSERT INTO invoice (repair_id, issue_date, payment_status) VALUES (%s, %s, 'Unpaid')",
            (repair_id, date.today()),
        )
        return cur.lastrowid


def set_invoice_payment(invoice_id, payment_status):
    db.execute("UPDATE invoice SET payment_status = %s WHERE invoice_id = %s", (payment_status, invoice_id))


def void_invoice(invoice_id):
    """Delete an unpaid invoice (e.g. issued by mistake) so its repair can be edited again."""
    with db.transaction() as cur:
        cur.execute("SELECT payment_status FROM invoice WHERE invoice_id = %s FOR UPDATE", (invoice_id,))
        row = cur.fetchone()
        if row is None:
            raise RuleError("That invoice doesn't exist.")
        if row["payment_status"] == "Paid":
            raise RuleError("A paid invoice can't be voided. Mark it unpaid first if it was a mistake.")
        cur.execute("DELETE FROM invoice WHERE invoice_id = %s", (invoice_id,))


# ------------------------------------------------------------------ reports

def dashboard_counts():
    return db.query(
        f"""SELECT (SELECT COUNT(*) FROM customer) AS customers,
                   (SELECT COUNT(*) FROM vehicle) AS vehicles,
                   (SELECT COUNT(*) FROM repair_order WHERE status <> 'Completed') AS open_repairs,
                   (SELECT COUNT(*) FROM appointment
                     WHERE status = 'Scheduled' AND scheduled_at >= NOW()) AS upcoming_appointments,
                   (SELECT COUNT(*) FROM part WHERE stock_quantity <= %s) AS low_stock_parts,
                   (SELECT COUNT(*) FROM repair_order AS ro
                     WHERE ro.status = 'Completed'
                       AND NOT EXISTS (SELECT 1 FROM invoice AS i WHERE i.repair_id = ro.repair_id)
                   ) AS ready_to_invoice,
                   (SELECT COUNT(*) FROM invoice WHERE payment_status = 'Unpaid') AS unpaid_invoices,
                   (SELECT COALESCE(SUM(ro.labor_cost + {_PARTS_TOTAL}), 0)
                      FROM invoice AS i JOIN repair_order AS ro ON ro.repair_id = i.repair_id
                     WHERE i.payment_status = 'Unpaid') AS outstanding""",
        (LOW_STOCK_THRESHOLD,), one=True,
    )


def report_monthly_revenue():
    """Invoiced amounts per month, split into labor/parts, and how much was collected."""
    return db.query(
        f"""SELECT YEAR(i.issue_date) AS yr, MONTH(i.issue_date) AS mon,
                   COUNT(*) AS invoices,
                   SUM(ro.labor_cost) AS labor,
                   SUM({_PARTS_TOTAL}) AS parts,
                   SUM(ro.labor_cost + {_PARTS_TOTAL}) AS total,
                   SUM(CASE WHEN i.payment_status = 'Paid'
                            THEN ro.labor_cost + {_PARTS_TOTAL} ELSE 0 END) AS collected
            FROM invoice AS i
            JOIN repair_order AS ro ON ro.repair_id = i.repair_id
            GROUP BY YEAR(i.issue_date), MONTH(i.issue_date)
            ORDER BY yr, mon"""
    )


def report_mechanic_workload():
    return db.query(
        """SELECT m.mechanic_id, m.first_name, m.last_name, m.specialty,
                  COUNT(ro.repair_id) AS total_repairs,
                  COALESCE(SUM(ro.status = 'Completed'), 0) AS completed,
                  COALESCE(SUM(ro.status <> 'Completed'), 0) AS open_repairs,
                  COALESCE(SUM(CASE WHEN ro.status = 'Completed' THEN ro.labor_cost END), 0) AS labor_billed,
                  AVG(CASE WHEN ro.status = 'Completed'
                           THEN DATEDIFF(ro.date_completed, ro.date_opened) END) AS avg_days
           FROM mechanic AS m
           LEFT JOIN repair_order AS ro ON ro.mechanic_id = m.mechanic_id
           GROUP BY m.mechanic_id, m.first_name, m.last_name, m.specialty
           ORDER BY completed DESC, labor_billed DESC"""
    )


def report_top_parts(limit=10):
    return db.query(
        """SELECT p.part_id, p.part_name, p.stock_quantity,
                  SUM(rp.quantity_used) AS units_used,
                  COUNT(DISTINCT rp.repair_id) AS repairs,
                  SUM(rp.quantity_used * rp.unit_price_at_use) AS revenue
           FROM part AS p
           JOIN repair_part AS rp ON rp.part_id = p.part_id
           GROUP BY p.part_id, p.part_name, p.stock_quantity
           ORDER BY revenue DESC
           LIMIT %s""",
        (limit,),
    )


def report_customer_spend():
    """Invoiced totals per customer, including customers with nothing invoiced yet."""
    return db.query(
        f"""SELECT c.customer_id, c.first_name, c.last_name,
                   COUNT(i.invoice_id) AS invoices,
                   COALESCE(SUM(CASE WHEN i.invoice_id IS NOT NULL
                                     THEN ro.labor_cost + {_PARTS_TOTAL} END), 0) AS billed,
                   COALESCE(SUM(CASE WHEN i.payment_status = 'Unpaid'
                                     THEN ro.labor_cost + {_PARTS_TOTAL} END), 0) AS outstanding
            FROM customer AS c
            LEFT JOIN vehicle AS v ON v.customer_id = c.customer_id
            LEFT JOIN repair_order AS ro ON ro.vehicle_id = v.vehicle_id
            LEFT JOIN invoice AS i ON i.repair_id = ro.repair_id
            GROUP BY c.customer_id, c.first_name, c.last_name
            ORDER BY billed DESC, c.last_name"""
    )


def report_repair_status():
    return db.query(
        """SELECT status, COUNT(*) AS repairs FROM repair_order
           GROUP BY status ORDER BY FIELD(status, 'Pending', 'In Progress', 'Completed')"""
    )
