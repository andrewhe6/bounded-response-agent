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
| T1030 Data Transfer Size Limits | series upload_bytes | `restrict_helper_flow`, `block_partner_destination`, `rate_limit_partner_sync` (in part) |
| T1036.005 Match Legitimate Resource Name or Location | P2 | `set_read_only`, `quarantine_document` |
| T1059 Command and Scripting Interpreter | P2 | `set_read_only`, `quarantine_document` |
| T1080 Taint Shared Content | P7 | `quarantine_document` |
| T1105 Ingress Tool Transfer | P7 | `restrict_helper_flow`, `block_partner_destination`, `quarantine_document`, `rate_limit_partner_sync` (in part) |
| T1110 Brute Force | S4 | `revoke_reporting_key`, `suspend_share_link` |
| T1190 Exploit Public-Facing Application | S4 | nothing it declares |
| T1213 Data from Information Repositories | P3, series documents_read | `revoke_reporting_key`, `suspend_share_link` |
| T1485 Data Destruction | P3, series documents_written | `revoke_reporting_key`, `set_read_only`, `suspend_share_link` |
| T1537 Transfer Data to Cloud Account | P1, limit L1 | `restrict_helper_flow`, `block_partner_destination`, `rate_limit_partner_sync` (in part) |
| T1550.001 Application Access Token | P3 | `revoke_reporting_key`, `suspend_share_link` |
| T1565.001 Stored Data Manipulation | P3, series documents_written | `revoke_reporting_key`, `set_read_only`, `quarantine_document`, `suspend_share_link` |
| T1567 Exfiltration Over Web Service | P1, series upload_bytes, limit L1 | `restrict_helper_flow`, `block_partner_destination`, `rate_limit_partner_sync` (in part) |
| T1595.003 Wordlist Scanning | S4 | nothing it declares |
| T1685 Disable or Modify Tools | P5 | nothing it declares |

**Seen by nothing** (29 of the 48 vetted techniques): T1005, T1020, T1021, T1021.004, T1029, T1041, T1048, T1048.003, T1053, T1071, T1071.001, T1074, T1078, T1083, T1098, T1110.001, T1110.003, T1110.004, T1119, T1133, T1136, T1486, T1528, T1530, T1531, T1552, T1552.001, T1560, T1567.002.

## The sign-in app

| Technique | Seen by | Countered by |
| --- | --- | --- |
| T1078 Valid Accounts | S2 | `disable_account`, `end_sessions`, `reset_credential` |
| T1110 Brute Force | S1, S2, S3, series logins | `rate_limit_logins` (in part), `disable_account`, `block_client`, `reset_credential` |

**Seen by nothing** (46 of the 48 vetted techniques): T1005, T1020, T1021, T1021.004, T1029, T1030, T1036, T1036.005, T1041, T1048, T1048.003, T1053, T1059, T1071, T1071.001, T1074, T1080, T1083, T1098, T1105, T1110.001, T1110.003, T1110.004, T1119, T1133, T1136, T1190, T1213, T1485, T1486, T1528, T1530, T1531, T1537, T1550, T1550.001, T1552, T1552.001, T1560, T1565, T1565.001, T1567, T1567.002, T1595, T1595.003, T1685.

## The range

| Technique | Seen by | Countered by |
| --- | --- | --- |
| T1005 Data from Local System | R7, R8, series files_read | `quarantine_file`, `disable_account`, `isolate_host` |
| T1020 Automated Exfiltration | series egress_bytes | `block_destination`, `isolate_host` |
| T1021 Remote Services | R19 | `rate_limit_logins` (in part), `block_client`, `end_sessions`, `isolate_host` |
| T1021.004 SSH | R19 | `rate_limit_logins` (in part), `block_client`, `end_sessions`, `isolate_host` |
| T1029 Scheduled Transfer | R12 | `block_destination`, `isolate_host` |
| T1030 Data Transfer Size Limits | series egress_bytes | `block_destination`, `isolate_host` |
| T1036 Masquerading | R2 | `quarantine_file` |
| T1036.005 Match Legitimate Resource Name or Location | R2 | `quarantine_file` |
| T1041 Exfiltration Over C2 Channel | R1, series egress_bytes | `quarantine_file`, `block_destination`, `isolate_host` |
| T1048 Exfiltration Over Alternative Protocol | R1 | `block_destination`, `isolate_host` |
| T1053 Scheduled Task/Job | R12 | nothing it declares |
| T1059 Command and Scripting Interpreter | R2, R3 | `quarantine_file` |
| T1071 Application Layer Protocol | R1 | `quarantine_file`, `block_destination`, `isolate_host` |
| T1074 Data Staged | R5, R6 | nothing it declares |
| T1078 Valid Accounts | R19, R8, S2 | `end_sessions`, `reset_credential`, `disable_account` |
| T1080 Taint Shared Content | R6 | `quarantine_file` |
| T1083 File and Directory Discovery | R7 | `quarantine_file` |
| T1098 Account Manipulation | R10, R11 | `disable_account` |
| T1105 Ingress Tool Transfer | R6 | `quarantine_file`, `block_destination`, `isolate_host` |
| T1110 Brute Force | S1, S2, S3, S4, series logins | `rate_limit_logins` (in part), `block_client`, `revoke_key`, `reset_credential`, `disable_account`, `isolate_host` |
| T1119 Automated Collection | R7, series files_read | `quarantine_file`, `disable_account` |
| T1133 External Remote Services | R19 | `end_sessions` |
| T1136 Create Account | R9 | `disable_account` |
| T1190 Exploit Public-Facing Application | R3, S4 | `rate_limit_logins` (in part), `block_client`, `isolate_host` |
| T1213 Data from Information Repositories | R20, R8 | `revoke_key`, `disable_account` |
| T1485 Data Destruction | R20, R4, series files_changed | `revoke_key` |
| T1486 Data Encrypted for Impact | R4, series files_changed | `quarantine_file` |
| T1528 Steal Application Access Token | R13 | `revoke_key`, `reset_credential` |
| T1530 Data from Cloud Storage | R14 | `revoke_key` |
| T1531 Account Access Removal | R11 | `disable_account` |
| T1537 Transfer Data to Cloud Account | R1 | `block_destination` |
| T1550 Use Alternate Authentication Material | R14 | `revoke_key`, `reset_credential`, `isolate_host` |
| T1550.001 Application Access Token | R14 | `revoke_key`, `reset_credential`, `isolate_host` |
| T1552 Unsecured Credentials | R8 | `revoke_key`, `quarantine_file`, `reset_credential` |
| T1552.001 Credentials In Files | R8 | `quarantine_file` |
| T1560 Archive Collected Data | R5 | `quarantine_file` |
| T1565 Data Manipulation | R20, R4 | `revoke_key`, `quarantine_file` |
| T1565.001 Stored Data Manipulation | R20, series records_changed | `revoke_key`, `quarantine_file` |
| T1567 Exfiltration Over Web Service | R1, series egress_bytes | `block_destination`, `isolate_host` |
| T1567.002 Exfiltration to Cloud Storage | R1 | `block_destination`, `isolate_host` |
| T1595 Active Scanning | R18 | `rate_limit_logins` (in part), `block_client` |
| T1595.003 Wordlist Scanning | S4, series requests | `rate_limit_logins` (in part), `block_client` |
| T1685 Disable or Modify Tools | R15 | nothing it declares |

**Seen by nothing** (5 of the 48 vetted techniques): T1048.003, T1071.001, T1110.001, T1110.003, T1110.004.
