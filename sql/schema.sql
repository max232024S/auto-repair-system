-- Auto Repair & Maintenance Management System | CS 4604
-- Final eight-table schema (MySQL 8.0.16+)
-- For a FRESH/EMPTY database only. This script does NOT migrate existing tables.
-- Do not run against your already-populated local auto_repair_db.
-- The database name is intentionally consistent with the Flask .env example.
CREATE DATABASE IF NOT EXISTS auto_repair_db CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE auto_repair_db;

CREATE TABLE customer (
    customer_id INT AUTO_INCREMENT PRIMARY KEY,
    first_name VARCHAR(50) NOT NULL,
    last_name VARCHAR(50) NOT NULL,
    email VARCHAR(255) NOT NULL UNIQUE,
    phone VARCHAR(20) NULL,
    created_at TIMESTAMP NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB;

CREATE TABLE vehicle (
    vehicle_id INT AUTO_INCREMENT PRIMARY KEY,
    customer_id INT NOT NULL,
    vin CHAR(17) NOT NULL UNIQUE,
    make VARCHAR(50) NOT NULL,
    model VARCHAR(50) NOT NULL,
    model_year SMALLINT NOT NULL,
    mileage INT NOT NULL DEFAULT 0,
    CONSTRAINT fk_vehicle_customer FOREIGN KEY (customer_id)
        REFERENCES customer(customer_id) ON DELETE RESTRICT,
    CONSTRAINT chk_vehicle_year CHECK (model_year BETWEEN 1886 AND 2100),
    CONSTRAINT chk_vehicle_mileage CHECK (mileage >= 0)
) ENGINE=InnoDB;

CREATE TABLE appointment (
    appointment_id INT AUTO_INCREMENT PRIMARY KEY,
    vehicle_id INT NOT NULL,
    scheduled_at DATETIME NOT NULL,
    reason VARCHAR(255) NOT NULL,
    status ENUM('Scheduled', 'Canceled', 'Completed') NOT NULL DEFAULT 'Scheduled',
    CONSTRAINT fk_appointment_vehicle FOREIGN KEY (vehicle_id)
        REFERENCES vehicle(vehicle_id) ON DELETE RESTRICT
) ENGINE=InnoDB;

CREATE TABLE mechanic (
    mechanic_id INT AUTO_INCREMENT PRIMARY KEY,
    first_name VARCHAR(50) NOT NULL,
    last_name VARCHAR(50) NOT NULL,
    specialty VARCHAR(100) NULL
) ENGINE=InnoDB;

CREATE TABLE repair_order (
    repair_id INT AUTO_INCREMENT PRIMARY KEY,
    vehicle_id INT NOT NULL,
    mechanic_id INT NOT NULL,
    appointment_id INT NOT NULL UNIQUE,
    description VARCHAR(500) NOT NULL,
    status ENUM('Pending', 'In Progress', 'Completed') NOT NULL DEFAULT 'Pending',
    date_opened DATE NOT NULL,
    date_completed DATE NULL,
    labor_cost DECIMAL(10,2) NOT NULL DEFAULT 0.00,
    CONSTRAINT fk_order_vehicle FOREIGN KEY (vehicle_id)
        REFERENCES vehicle(vehicle_id) ON DELETE RESTRICT,
    CONSTRAINT fk_order_mechanic FOREIGN KEY (mechanic_id)
        REFERENCES mechanic(mechanic_id) ON DELETE RESTRICT,
    CONSTRAINT fk_order_appointment FOREIGN KEY (appointment_id)
        REFERENCES appointment(appointment_id) ON DELETE RESTRICT,
    CONSTRAINT chk_labor_cost CHECK (labor_cost >= 0)
) ENGINE=InnoDB;

CREATE TABLE part (
    part_id INT AUTO_INCREMENT PRIMARY KEY,
    part_name VARCHAR(100) NOT NULL,
    unit_price DECIMAL(10,2) NOT NULL,
    stock_quantity INT NOT NULL DEFAULT 0,
    CONSTRAINT chk_part_price CHECK (unit_price >= 0),
    CONSTRAINT chk_part_stock CHECK (stock_quantity >= 0)
) ENGINE=InnoDB;

CREATE TABLE repair_part (
    repair_id INT NOT NULL,
    part_id INT NOT NULL,
    quantity_used INT NOT NULL,
    unit_price_at_use DECIMAL(10,2) NOT NULL,
    PRIMARY KEY (repair_id, part_id),
    CONSTRAINT fk_repairpart_repair FOREIGN KEY (repair_id)
        REFERENCES repair_order(repair_id) ON DELETE RESTRICT,
    CONSTRAINT fk_repairpart_part FOREIGN KEY (part_id)
        REFERENCES part(part_id) ON DELETE RESTRICT,
    CONSTRAINT chk_quantity_used CHECK (quantity_used >= 0),
    CONSTRAINT chk_unit_price_at_use CHECK (unit_price_at_use >= 0)
) ENGINE=InnoDB;

CREATE TABLE invoice (
    invoice_id INT AUTO_INCREMENT PRIMARY KEY,
    repair_id INT NOT NULL UNIQUE,
    issue_date DATE NOT NULL,
    payment_status ENUM('Unpaid', 'Paid') NOT NULL DEFAULT 'Unpaid',
    CONSTRAINT fk_invoice_repair FOREIGN KEY (repair_id)
        REFERENCES repair_order(repair_id) ON DELETE RESTRICT
) ENGINE=InnoDB;
