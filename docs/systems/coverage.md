# Technique coverage

What each shipped system's reviewed rules, counted series and limits can see of the vetted subset of
MITRE ATT&CK 20.1 and D3FEND 1.6.0, and which of its actions counter
each technique by the D3FEND techniques they apply. A tag means activity is consistent with a technique:
evidence to weigh, never proof of intent and never authority. D3FEND relates techniques through the
artifacts they share, so some of its relations are broad; `reference/attack/selection.json` adds the
reviewed ones it leaves out. Written by `dev/coverage.py`; the offline suite checks that it is current.

## The warehouse lab

| Technique | Seen by | Countered by |
| --- | --- | --- |
| T1005 Data from Local System | R3, series inventory_rows_read_total | `disable_account`, `isolate_workstation` |
| T1020 Automated Exfiltration | limit L1 | `restrict_network_flow`, `block_one_destination`, `isolate_workstation` |
| T1030 Data Transfer Size Limits | series gateway_bytes_total | `restrict_network_flow`, `block_one_destination`, `isolate_workstation` |
| T1036.005 Match Legitimate Resource Name or Location | R1 | nothing it declares |
| T1041 Exfiltration Over C2 Channel | R2, series gateway_bytes_total, limit L1 | `restrict_network_flow`, `block_one_destination`, `isolate_workstation` |
| T1048 Exfiltration Over Alternative Protocol | R2, series gateway_bytes_total | `restrict_network_flow`, `block_one_destination`, `isolate_workstation` |
| T1078 Valid Accounts | R1 | `disable_account` |
| T1119 Automated Collection | R3, series inventory_rows_read_total | `disable_account` |
| T1213 Data from Information Repositories | R3 | `disable_account` |
| T1567 Exfiltration Over Web Service | R2 | `restrict_network_flow`, `block_one_destination`, `isolate_workstation` |
| T1685 Disable or Modify Tools | R5 | nothing it declares |

**Seen by nothing** (36 of the 48 vetted techniques): T1021, T1021.004, T1029, T1048.003, T1053, T1059, T1071, T1071.001, T1074, T1080, T1083, T1098, T1105, T1110, T1110.001, T1110.003, T1110.004, T1133, T1136, T1190, T1485, T1486, T1528, T1530, T1531, T1537, T1550, T1550.001, T1552, T1552.001, T1560, T1565, T1565.001, T1567.002, T1595, T1595.003.

## The document portal

| Technique | Seen by | Countered by |
| --- | --- | --- |
| T1030 Data Transfer Size Limits | series upload_bytes | `restrict_helper_flow`, `block_partner_destination` |
| T1036.005 Match Legitimate Resource Name or Location | P2 | `set_read_only`, `quarantine_document` |
| T1059 Command and Scripting Interpreter | P2 | `set_read_only`, `quarantine_document` |
| T1080 Taint Shared Content | P7 | `quarantine_document` |
| T1105 Ingress Tool Transfer | P7 | `restrict_helper_flow`, `block_partner_destination`, `quarantine_document` |
| T1110 Brute Force | S4 | `revoke_reporting_key` |
| T1190 Exploit Public-Facing Application | S4 | nothing it declares |
| T1213 Data from Information Repositories | P3, series documents_read | `revoke_reporting_key` |
| T1485 Data Destruction | P3, series documents_written | `revoke_reporting_key`, `set_read_only` |
| T1537 Transfer Data to Cloud Account | P1, limit L1 | `restrict_helper_flow`, `block_partner_destination` |
| T1550.001 Application Access Token | P3 | `revoke_reporting_key` |
| T1565.001 Stored Data Manipulation | P3, series documents_written | `revoke_reporting_key`, `set_read_only`, `quarantine_document` |
| T1567 Exfiltration Over Web Service | P1, series upload_bytes, limit L1 | `restrict_helper_flow`, `block_partner_destination` |
| T1595.003 Wordlist Scanning | S4 | nothing it declares |
| T1685 Disable or Modify Tools | P5 | nothing it declares |

**Seen by nothing** (29 of the 48 vetted techniques): T1005, T1020, T1021, T1021.004, T1029, T1041, T1048, T1048.003, T1053, T1071, T1071.001, T1074, T1078, T1083, T1098, T1110.001, T1110.003, T1110.004, T1119, T1133, T1136, T1486, T1528, T1530, T1531, T1552, T1552.001, T1560, T1567.002.

## The sign-in app

| Technique | Seen by | Countered by |
| --- | --- | --- |
| T1078 Valid Accounts | S2 | `disable_account`, `end_sessions`, `reset_credential` |
| T1110 Brute Force | S1, S2, S3, series logins | `rate_limit_logins` (in part), `disable_account`, `block_client`, `reset_credential` |

**Seen by nothing** (46 of the 48 vetted techniques): T1005, T1020, T1021, T1021.004, T1029, T1030, T1036, T1036.005, T1041, T1048, T1048.003, T1053, T1059, T1071, T1071.001, T1074, T1080, T1083, T1098, T1105, T1110.001, T1110.003, T1110.004, T1119, T1133, T1136, T1190, T1213, T1485, T1486, T1528, T1530, T1531, T1537, T1550, T1550.001, T1552, T1552.001, T1560, T1565, T1565.001, T1567, T1567.002, T1595, T1595.003, T1685.
