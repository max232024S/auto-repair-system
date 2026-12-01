-- Auto Repair & Maintenance Management System | CS 4604
-- Seed data for the FINAL eight-table schema.
-- Run ONCE on a fresh, empty database AFTER schema.sql.
-- Do NOT run against your already-populated local auto_repair_db.
-- All names, contact details, and VINs are synthetic; VINs are not verified
-- against the listed makes/models and should NOT be used for vPIC demos.
-- Inventory stock_quantity values are already the remaining quantities after
-- historical repair_part usage: do not deduct these seeded usages again.
USE auto_repair_db;
START TRANSACTION;

INSERT INTO customer (customer_id, first_name, last_name, email, phone) VALUES
(1, 'John', 'Smith', 'john.smith@example.com', '540-555-0101'),
(2, 'Sarah', 'Johnson', 'sarah.johnson@example.com', '540-555-0102'),
(3, 'Michael', 'Brown', 'michael.brown@example.com', '540-555-0103'),
(4, 'Emily', 'Davis', 'emily.davis@example.com', '540-555-0104'),
(5, 'Robert', 'Wilson', 'robert.wilson@example.com', '540-555-0105');

INSERT INTO vehicle (vehicle_id, customer_id, vin, make, model, model_year, mileage) VALUES
(1, 1, '1HGCM82633A004352', 'Toyota', 'Camry', 2023, 42000),
(2, 1, '1HGCM82633A004353', 'Honda', 'Civic', 2020, 68000),
(3, 2, '1HGCM82633A004354', 'Ford', 'F-150', 2019, 89000),
(4, 3, '1HGCM82633A004355', 'Chevrolet', 'Malibu', 2021, 51000),
(5, 4, '1HGCM82633A004356', 'Nissan', 'Altima', 2018, 105000),
(6, 5, '1HGCM82633A004357', 'Hyundai', 'Elantra', 2022, 31000),
(7, 5, '1HGCM82633A004358', 'Toyota', 'RAV4', 2024, 18000);

INSERT INTO mechanic (mechanic_id, first_name, last_name, specialty) VALUES
(1, 'James', 'Anderson', 'Engine Diagnostics'),
(2, 'David', 'Martinez', 'Brake Systems'),
(3, 'Michael', 'Thompson', 'Transmission Repair'),
(4, 'Sarah', 'Williams', 'General Maintenance'),
(5, 'Robert', 'Davis', 'Electrical Systems');

INSERT INTO appointment (appointment_id, vehicle_id, scheduled_at, reason, status) VALUES
(1, 1, '2026-09-10 09:00:00', 'Oil change and routine inspection', 'Completed'),
(2, 1, '2026-10-15 10:30:00', 'Brake inspection and replacement', 'Completed'),
(3, 2, '2026-10-20 11:00:00', 'Tire rotation', 'Completed'),
(4, 3, '2026-10-21 08:30:00', 'Transmission inspection', 'Completed'),
(5, 4, '2026-10-22 13:00:00', 'Battery replacement', 'Completed'),
(6, 5, '2026-10-25 09:30:00', 'Engine warning light diagnostic', 'Completed'),
(7, 5, '2026-11-05 14:00:00', 'Air filter and fluid inspection', 'Completed'),
(8, 6, '2026-11-12 10:00:00', 'Brake fluid service', 'Completed'),
(9, 7, '2026-11-20 09:00:00', 'Oil change and tire inspection', 'Completed'),
(10, 3, '2026-12-03 11:00:00', 'Tire replacement', 'Scheduled'),
(11, 1, '2026-12-08 13:30:00', 'Annual maintenance inspection', 'Scheduled'),
(12, 2, '2026-11-25 15:00:00', 'Suspension inspection', 'Canceled');

INSERT INTO repair_order
(repair_id, vehicle_id, mechanic_id, appointment_id, description, status, date_opened, date_completed, labor_cost) VALUES
(1, 1, 4, 1, 'Performed oil and filter change with routine inspection.', 'Completed', '2026-09-10', '2026-09-10', 45.00),
(2, 1, 2, 2, 'Replaced front brake pads and inspected brake rotors.', 'Completed', '2026-10-15', '2026-10-15', 180.00),
(3, 2, 4, 3, 'Rotated all four tires and checked tire pressure.', 'Completed', '2026-10-20', '2026-10-20', 45.00),
(4, 3, 3, 4, 'Inspected transmission following reports of rough shifting.', 'Completed', '2026-10-21', '2026-10-22', 150.00),
(5, 4, 5, 5, 'Replaced vehicle battery and tested charging system.', 'Completed', '2026-10-22', '2026-10-22', 85.00),
(6, 5, 1, 6, 'Diagnosed check engine light and replaced faulty spark plugs.', 'Completed', '2026-10-25', '2026-10-26', 160.00),
(7, 5, 4, 7, 'Inspecting air filtration and fluid systems.', 'In Progress', '2026-11-05', NULL, 35.00),
(8, 6, 2, 8, 'Brake fluid replacement awaiting final inspection.', 'In Progress', '2026-11-12', NULL, 95.00),
(9, 7, 4, 9, 'Oil change and tire inspection awaiting service.', 'Pending', '2026-11-20', NULL, 0.00);

INSERT INTO part (part_id, part_name, unit_price, stock_quantity) VALUES
(1, 'Engine Oil - 5 Quart', 32.99, 25),
(2, 'Oil Filter', 12.50, 40),
(3, 'Front Brake Pad Set', 85.00, 12),
(4, 'Rear Brake Pad Set', 75.00, 8),
(5, 'Car Battery', 145.00, 6),
(6, 'Spark Plug', 14.50, 30),
(7, 'Engine Air Filter', 22.00, 18),
(8, 'Cabin Air Filter', 19.50, 15),
(9, 'Brake Fluid - 1 Liter', 18.00, 10),
(10, 'Transmission Fluid - 1 Quart', 16.75, 20),
(11, 'Windshield Wiper Set', 28.00, 3),
(12, 'Serpentine Belt', 48.00, 2);

INSERT INTO repair_part (repair_id, part_id, quantity_used, unit_price_at_use) VALUES
(1, 1, 1, 32.99),
(1, 2, 1, 12.50),
(1, 7, 1, 22.00),
(2, 3, 1, 85.00),
(2, 4, 1, 75.00),
(2, 9, 1, 18.00),
(3, 11, 1, 28.00),
(4, 10, 2, 16.75),
(5, 5, 1, 145.00),
(5, 11, 1, 28.00),
(6, 6, 4, 14.50),
(6, 7, 1, 22.00),
(6, 2, 1, 12.50),
(7, 7, 1, 22.00),
(7, 8, 1, 19.50),
(8, 9, 2, 18.00);

INSERT INTO invoice (invoice_id, repair_id, issue_date, payment_status) VALUES
(1, 1, '2026-09-10', 'Paid'),
(2, 2, '2026-10-15', 'Paid'),
(3, 3, '2026-10-20', 'Paid'),
(4, 4, '2026-10-22', 'Unpaid'),
(5, 5, '2026-10-22', 'Paid'),
(6, 6, '2026-10-26', 'Unpaid');

COMMIT;
