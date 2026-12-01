-- Auto Repair & Maintenance Management System | CS 4604
-- Sprint 1 read-only queries + rollback-safe CRUD smoke test.
-- Requires schema.sql and seed.sql to have been executed successfully.
-- No destructive schema changes; the test transaction ends with ROLLBACK.
-- Do not use this as a substitute for application-level validation.
USE auto_repair_db;

-- 1. Row counts: expected 5, 7, 5, 12, 9, 12, 16, 6 (total 72).
SELECT 'customer' AS table_name, COUNT(*) AS row_count FROM customer
UNION ALL SELECT 'vehicle', COUNT(*) FROM vehicle
UNION ALL SELECT 'mechanic', COUNT(*) FROM mechanic
UNION ALL SELECT 'appointment', COUNT(*) FROM appointment
UNION ALL SELECT 'repair_order', COUNT(*) FROM repair_order
UNION ALL SELECT 'part', COUNT(*) FROM part
UNION ALL SELECT 'repair_part', COUNT(*) FROM repair_part
UNION ALL SELECT 'invoice', COUNT(*) FROM invoice;

-- 2. Customers and their registered vehicles.
SELECT c.customer_id, CONCAT(c.first_name, ' ', c.last_name) AS customer_name,
       v.vehicle_id, v.make, v.model, v.model_year, v.mileage
FROM customer AS c
JOIN vehicle AS v ON v.customer_id = c.customer_id
ORDER BY c.customer_id, v.vehicle_id;

-- 3. Appointments with owner and vehicle, including canceled ones.
SELECT a.appointment_id, a.scheduled_at, a.reason, a.status,
       CONCAT(c.first_name, ' ', c.last_name) AS customer_name,
       CONCAT(v.make, ' ', v.model) AS vehicle
FROM appointment AS a
JOIN vehicle AS v ON v.vehicle_id = a.vehicle_id
JOIN customer AS c ON c.customer_id = v.customer_id
ORDER BY a.scheduled_at, a.appointment_id;

-- 4. Future scheduled appointments (depends on the date when executed).
SELECT a.appointment_id, a.scheduled_at, a.reason,
       CONCAT(v.make, ' ', v.model) AS vehicle
FROM appointment AS a
JOIN vehicle AS v ON v.vehicle_id = a.vehicle_id
WHERE a.status = 'Scheduled' AND a.scheduled_at >= NOW()
ORDER BY a.scheduled_at;

-- 5. Repair orders and assigned mechanics.
SELECT ro.repair_id, ro.appointment_id,
       CONCAT(v.make, ' ', v.model) AS vehicle,
       CONCAT(m.first_name, ' ', m.last_name) AS mechanic,
       ro.description, ro.status, ro.date_opened, ro.date_completed, ro.labor_cost
FROM repair_order AS ro
JOIN vehicle AS v ON v.vehicle_id = ro.vehicle_id
JOIN mechanic AS m ON m.mechanic_id = ro.mechanic_id
ORDER BY ro.repair_id;

-- 6. Customer repair history (customer -> vehicle -> repair order).
SELECT c.customer_id, CONCAT(c.first_name, ' ', c.last_name) AS customer_name,
       v.vehicle_id, v.make, v.model, ro.repair_id,
       ro.description, ro.status, ro.date_opened
FROM customer AS c
JOIN vehicle AS v ON v.customer_id = c.customer_id
JOIN repair_order AS ro ON ro.vehicle_id = v.vehicle_id
ORDER BY c.customer_id, ro.date_opened DESC;

-- 7. Parts used on each repair order, at historical price.
SELECT rp.repair_id, p.part_id, p.part_name,
       rp.quantity_used, rp.unit_price_at_use,
       rp.quantity_used * rp.unit_price_at_use AS line_total
FROM repair_part AS rp
JOIN part AS p ON p.part_id = rp.part_id
ORDER BY rp.repair_id, p.part_id;

-- 8. Invoice totals = labor + historical parts charges.
-- For the provided seed data, totals by invoice_id should be:
-- 1: 112.49; 2: 358.00; 3: 73.00; 4: 183.50; 5: 258.00; 6: 252.50.
SELECT i.invoice_id, i.repair_id, i.payment_status, ro.labor_cost,
       COALESCE(SUM(rp.quantity_used * rp.unit_price_at_use), 0) AS parts_total,
       ro.labor_cost + COALESCE(SUM(rp.quantity_used * rp.unit_price_at_use), 0) AS invoice_total
FROM invoice AS i
JOIN repair_order AS ro ON ro.repair_id = i.repair_id
LEFT JOIN repair_part AS rp ON rp.repair_id = ro.repair_id
GROUP BY i.invoice_id, i.repair_id, i.payment_status, ro.labor_cost
ORDER BY i.invoice_id;

-- 9. Low inventory: fixed threshold for this demonstration.
SELECT part_id, part_name, unit_price, stock_quantity
FROM part
WHERE stock_quantity <= 5
ORDER BY stock_quantity, part_name;

-- 10. Repair status counts.
SELECT status, COUNT(*) AS repair_count
FROM repair_order
GROUP BY status
ORDER BY status;

-- 11. Number of completed repairs per mechanic (including zero).
SELECT m.mechanic_id, CONCAT(m.first_name, ' ', m.last_name) AS mechanic,
       COUNT(ro.repair_id) AS completed_repairs
FROM mechanic AS m
LEFT JOIN repair_order AS ro
    ON ro.mechanic_id = m.mechanic_id AND ro.status = 'Completed'
GROUP BY m.mechanic_id, m.first_name, m.last_name
ORDER BY completed_repairs DESC, m.mechanic_id;

-- 12. Integrity audit: an appointment should be for the same vehicle as its repair.
-- Expected: zero rows. This business rule is NOT enforced by the current FKs alone.
SELECT ro.repair_id, ro.vehicle_id AS repair_vehicle_id,
       a.vehicle_id AS appointment_vehicle_id
FROM repair_order AS ro
JOIN appointment AS a ON a.appointment_id = ro.appointment_id
WHERE ro.vehicle_id <> a.vehicle_id;

-- 13. CRUD smoke test. All changes are rolled back.
-- Executing this advances AUTO_INCREMENT counters even after rollback.
-- Use on the test database, not on a production environment.
START TRANSACTION;

-- CREATE customer and READ it.
INSERT INTO customer (first_name, last_name, email, phone)
VALUES ('Sprint', 'Test', 'sprint1-crud-test@example.invalid', '540-555-0199');
SET @crud_customer_id = LAST_INSERT_ID();
SELECT * FROM customer WHERE customer_id = @crud_customer_id;

-- UPDATE customer.
UPDATE customer SET phone = '540-555-9999'
WHERE customer_id = @crud_customer_id;
SELECT customer_id, phone FROM customer WHERE customer_id = @crud_customer_id;

-- CREATE a vehicle owned by that customer.
INSERT INTO vehicle (customer_id, vin, make, model, model_year, mileage)
VALUES (@crud_customer_id, 'TEST0000000000001', 'Test', 'Vehicle', 2022, 1000);
SET @crud_vehicle_id = LAST_INSERT_ID();
SELECT * FROM vehicle WHERE vehicle_id = @crud_vehicle_id;

-- CREATE an appointment and a mechanic for the repair order.
INSERT INTO appointment (vehicle_id, scheduled_at, reason, status)
VALUES (@crud_vehicle_id, '2026-12-15 10:00:00', 'CRUD test service', 'Scheduled');
SET @crud_appointment_id = LAST_INSERT_ID();

INSERT INTO mechanic (first_name, last_name, specialty)
VALUES ('Sprint', 'Mechanic', 'Testing');
SET @crud_mechanic_id = LAST_INSERT_ID();

-- CREATE a repair order.
INSERT INTO repair_order
(vehicle_id, mechanic_id, appointment_id, description, status, date_opened, labor_cost)
VALUES (@crud_vehicle_id, @crud_mechanic_id, @crud_appointment_id,
        'CRUD test repair', 'Pending', '2026-12-15', 50.00);
SET @crud_repair_id = LAST_INSERT_ID();
SELECT * FROM repair_order WHERE repair_id = @crud_repair_id;

-- UPDATE the repair order.
UPDATE repair_order SET status = 'Completed', date_completed = '2026-12-15'
WHERE repair_id = @crud_repair_id;

-- CREATE part, link it to repair, and CREATE invoice.
INSERT INTO part (part_name, unit_price, stock_quantity)
VALUES ('CRUD Test Part', 9.99, 10);
SET @crud_part_id = LAST_INSERT_ID();
INSERT INTO repair_part (repair_id, part_id, quantity_used, unit_price_at_use)
VALUES (@crud_repair_id, @crud_part_id, 2, 9.99);
UPDATE part SET stock_quantity = stock_quantity - 2
WHERE part_id = @crud_part_id AND stock_quantity >= 2;
INSERT INTO invoice (repair_id, issue_date, payment_status)
VALUES (@crud_repair_id, '2026-12-15', 'Unpaid');
SET @crud_invoice_id = LAST_INSERT_ID();
SELECT i.invoice_id, ro.labor_cost,
       SUM(rp.quantity_used * rp.unit_price_at_use) AS parts_total
FROM invoice AS i
JOIN repair_order AS ro ON ro.repair_id = i.repair_id
JOIN repair_part AS rp ON rp.repair_id = ro.repair_id
WHERE i.invoice_id = @crud_invoice_id
GROUP BY i.invoice_id, ro.labor_cost;

-- DELETE all temporary rows in FK-safe order.
DELETE FROM invoice WHERE invoice_id = @crud_invoice_id;
DELETE FROM repair_part WHERE repair_id = @crud_repair_id;
DELETE FROM repair_order WHERE repair_id = @crud_repair_id;
DELETE FROM appointment WHERE appointment_id = @crud_appointment_id;
DELETE FROM mechanic WHERE mechanic_id = @crud_mechanic_id;
DELETE FROM part WHERE part_id = @crud_part_id;
DELETE FROM vehicle WHERE vehicle_id = @crud_vehicle_id;
DELETE FROM customer WHERE customer_id = @crud_customer_id;

ROLLBACK;
