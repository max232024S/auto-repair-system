# Final demonstration and hosted verification

## Part A: hosted verification checklist (do this right after deploying)

Run through it on the Railway URL, signed in. Tick each box. Steps 1-10 match
the demo script below, so this doubles as a rehearsal.

- [ ] `/health` shows `"database":"connected"`
- [ ] Signed out, `/customers/` redirects to sign-in; a wrong password is refused
- [ ] 1. Create a customer
- [ ] 2. Register a vehicle for them
- [ ] 3. Schedule an appointment (future date)
- [ ] 4. Open a repair order from the appointment; appointment shows Completed
- [ ] 5. Mechanic is shown on the repair order
- [ ] 6. Add parts; labor shown
- [ ] 7. Parts page: stock dropped by the quantities used
- [ ] 8. Edit repair -> Completed with today's date
- [ ] 9. Issue invoice; total = labor + parts
- [ ] 10. Mark invoice paid
- [ ] 11. Refresh pages: data still there. Then Railway -> app service -> **Restart**,
       wait for it, refresh again: data still there (it's in MySQL, not in the app)
- [ ] Reports page and dashboard load and include the new invoice
- [ ] Printing an invoice (browser print preview) shows just the invoice

If anything fails, check the app service's Deploy logs first. See DEPLOYMENT.md troubleshooting.

## Part B: demo script (about 8-10 minutes)

Scenario: **Dana Lee brings her 2018 Ford F-150 in because the brakes are grinding.**
The point is to show the database doing the work: constraints, joins,
transactions and aggregates, not just pages.

Before the demo: sign in, open the dashboard, and have a MySQL client (Railway
MySQL service -> Data tab, or MySQL Workbench locally) ready on a second tab for
showing rows.

| # | Do this | Say / show this |
|---|---|---|
| 1 | **Customers -> New**: Dana Lee, `dana.lee@example.com`, `540-555-0150` | `customer` row. Try saving the same email again -> friendly "already in use" error: that's the UNIQUE constraint. |
| 1b | **Add vehicle** from her page: VIN `1FTFW1E50JFA00001`, Ford, F-150, 2018, 72000 mi | FK to `customer`. Mention VIN UNIQUE and the CHECK on model year. (VIN lookup works with real VINs.) |
| 2 | **Appointments -> New**: the F-150, tomorrow 9:00, "Grinding brakes" | `appointment` FK -> `vehicle`. Shows on the dashboard's upcoming list. |
| 3-4 | From the appointment, **Open repair order**: mechanic **David Martinez (Brake Systems)**, "Replace front brake pads", In Progress, labor 120.00 | `repair_order` references appointment, vehicle and mechanic. Appointment flips to Completed in the **same transaction**. Try picking an appointment for a different vehicle -> refused. |
| 5 | On the repair: **add Front Brake Pad Set x1** and **Brake Fluid x1**. Open **Parts** in another tab | Stock went 12 -> 11 and 10 -> 9. Then try a quantity larger than stock -> "Only N in stock", nothing changed: `SELECT ... FOR UPDATE` + rollback, and the CHECK (stock >= 0) backstop. |
| 5b | (Optional) **Parts -> Edit** Front Brake Pad Set price to 95.00, return to the repair | Line still shows 85.00: `repair_part.unit_price_at_use` keeps the historical price. Set it back. |
| 6 | **Edit** the repair -> Completed, today's date | Validation: completed needs a completion date, not before date opened. |
| 7 | **Issue invoice** | Total = 120.00 + 85.00 + 18.00 = **$223.00**, computed by SUM over `repair_part`. Try to add a part now -> refused (invoiced repairs are locked). |
| 8 | **Mark paid** | `payment_status` Unpaid -> Paid. Dashboard "outstanding" drops. |
| 9 | **Vehicles -> the F-150** (repair history), then **Reports** and the **dashboard** | Multi-table JOINs and GROUP BY: revenue by month, mechanic workload, top parts, customer spend, low stock. |

SQL to show in the MySQL client during the demo (optional but effective):

```sql
-- The invoice total straight from the tables
SELECT i.invoice_id, ro.labor_cost,
       SUM(rp.quantity_used * rp.unit_price_at_use) AS parts,
       ro.labor_cost + SUM(rp.quantity_used * rp.unit_price_at_use) AS total
FROM invoice i
JOIN repair_order ro ON ro.repair_id = i.repair_id
JOIN repair_part rp ON rp.repair_id = ro.repair_id
GROUP BY i.invoice_id, ro.labor_cost
ORDER BY i.invoice_id DESC LIMIT 1;

-- Referential integrity: this fails (customer has vehicles; ON DELETE RESTRICT)
DELETE FROM customer WHERE email = 'dana.lee@example.com';
```

## Backup talking points

- 111 automated tests (`python -m pytest`) run against a separate MySQL test
  database, including a concurrency test where 8 simultaneous requests compete
  for 3 units of stock and exactly 3 succeed.
- Security for a public URL: staff sign-in, CSRF tokens, secure cookies, no
  debug mode or error details in production, parameterized SQL.
