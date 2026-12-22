# Security policy

Report vulnerabilities privately via GitHub Security Advisories ("Report a vulnerability") on this repository.
Please do not open public issues for security problems. We aim to acknowledge within 7 days.

In scope: anything that could send user data off the computer, expose the app on the network, execute content
from imported documents, bypass the answer validation or safety gates, or cause the downloader to ignore its
guardrails.

Design commitments: loopback-only by default; Host-header check; token required for LAN exposure; every outbound
request passes `netguard.py`; imported documents are untrusted (sanitized, size-limited, sandboxed when shown);
no telemetry; no execution of model output; no vehicle commands.
