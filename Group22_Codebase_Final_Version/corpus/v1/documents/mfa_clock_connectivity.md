# MFA: checking device connectivity and time

Synthetic organizational policy created for this prototype. The authenticator and recovery procedures are fictional examples.

## Scope and safety

Use this guide when an employee initiated an approved sign-in but the expected authentication prompt is delayed or an authenticator reports a non-secret warning. The assistant cannot inspect the device or determine whether the account is secure. Authenticator, device, and operating-system versions are unknown.

Never ask for a password, one-time code, recovery code, enrolment secret, or screenshot that reveals them. An employee should not approve an authentication request they did not initiate.

## Checks

1. Ask which service the employee is signing in to and whether the sign-in was initiated by them. If the prompt is unexpected, stop and follow the actual organization's approved security-reporting procedure.
2. Ask whether the authentication device has normal network connectivity. The employee can check locally without sharing private network details or account contents.
3. If permitted by actual device policy, the employee may verify that automatic date and time are enabled. Android and iOS menu names vary by release; do not invent a specific path.
4. Ask whether the approved authenticator is available and whether it shows the intended account. Do not request the displayed code or instruct the employee to remove an authentication factor.
5. If the service permits a retry, try the employee-initiated sign-in once and ask whether the expected prompt appears. Avoid repeated notifications and do not infer that sign-in succeeded.
6. If the symptom remains, offer an editable support request with the service, platform, approximate time, non-secret warning, and steps attempted.

## Escalation

Identity verification, factor replacement, and account recovery belong to the actual support team. This assistant cannot bypass authentication, verify identity, or promise that the issue is resolved.
