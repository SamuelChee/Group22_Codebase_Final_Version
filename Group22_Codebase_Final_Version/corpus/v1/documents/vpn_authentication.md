# VPN: authentication and fictional error SYN-VPN-01

Synthetic organizational policy created for this prototype. All company procedures and the example error identifier below are fictional.

## Recognising the example

`SYN-VPN-01` is a made-up training identifier for a VPN sign-in attempt that did not complete. It is not a real vendor, Windows, macOS, or network error code. Do not apply this mapping to a different error. Product and operating-system versions are unspecified.

## Checks

1. Check the published VPN service status. If the service has an active incident, share its update and avoid making unsupported claims about the individual cause.
2. Ask whether the employee initiated the sign-in and whether an expected MFA prompt appeared. A prompt must be approved only for a sign-in the employee recognises.
3. Confirm that the approved VPN profile is selected and that the device has ordinary internet access. Do not request the profile's secret settings or a screenshot containing credentials.
4. If the approved authenticator is used, ask the employee to verify connectivity on their own device and check whether the account shown is the one they intended to use. The employee must not disclose a code.
5. Ask the employee to retry the sign-in once. Do not repeatedly submit prompts, reset the account, or change authentication factors on the employee's behalf.

## When to involve IT

Offer a reviewed support request if the issue persists, the authentication device is unavailable, or the employee sees an unrecognised prompt. Record `SYN-VPN-01` only if it actually appeared in the synthetic exercise; otherwise preserve the real non-secret error text without substituting a code.

Useful ticket details include the affected service, operating system, approximate start time, and whether a prompt appeared. Passwords, one-time codes, recovery codes, and private message contents must not be included. Identity verification and factor recovery are IT-managed processes, not actions the assistant can perform.
