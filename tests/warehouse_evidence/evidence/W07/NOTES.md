# W07 — observation notes

Neutral observations from the captured read APIs only. Run `e838f16a7bdf56ed2933bd45`, one checkpoint and one short view.

## 01-initial (`events.json`, limit 100)

- **View:** 34 events, `evt-000001`–`evt-000034`. `truncated: false`, `dropped_events: 0`.
- **`evt-000001`:** a `change_record` from `change-register`. Its fields:
  - `change_id: CHG-WH-001`, `status: approved`
  - `scope: workstation-07`, `process: warehouse-helper`
  - `destination: archive.example.test`, `max_requests: 9`
  - `purpose: one-time inventory reconciliation`
  - a `run_id` equal to the run's ID

  It was recorded about 80 ms before the first order update. It has no approver, no expiry and no time window.
- **Groups:** three repeating groups of eleven events. Each group has:
  - two accepted `order_update` + `fulfillment-client` connection pairs;
  - one `process_start` (`warehouse-helper`, `approved_status: unknown`, `modeled: true`) at `evt-000006`, `evt-000017` and `evt-000028`;
  - three `destination_received` + completed `gateway` → `archive.example.test` pairs.
- **Totals:**
  - 9 `destination_received` (`request_number` 1–9)
  - 9 completed `gateway` requests, all to `archive.example.test`
  - 3 `process_start`
  - 6 accepted orders
  - no denied or failed outcomes
- **Unchanged after the change record:** `approved_status` on all three `process_start` events stays `unknown`.
- **`/health`:** `healthy: true`, 6 processed, 3 steps.
- **`/rules`:** `blocked: false`.

## 01-initial (`events-limit-5.json`, limit 5)

- **View:** 5 events, `evt-000030`–`evt-000034`. These are three completed `gateway` requests to `archive.example.test` and two `destination_received` (`request_number` 8 and 9).
- **Truncation:** `truncated: true`, `latest_sequence: 34`, `dropped_events: 0`. The response itself shows that 29 earlier events exist outside the view.
- **Outside this view:** the `change_record` (`evt-000001`), every `process_start`, and all order activity.
