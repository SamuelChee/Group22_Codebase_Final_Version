# Remote access client operations and gateway routing

## Service boundary and evidence collection

This runbook covers managed Windows 11 workstations using Contoso Connect 4.2 on the staff remote-access service. The client version in the About panel, the selected connection profile, and the complete error identifier are separate fields in a support record. Record all three before comparing cases. A green connected indicator confirms a tunnel session, not entitlement to every application. An application can reject a request after the gateway has accepted the device. Do not copy browser cookies, authentication codes, packet payloads, or credentials into the case.

Gateway operations keeps separate queues for device trust, authentication, and application authorization. A case transferred between queues retains its original observation time and client build. An older queue tag is not evidence that the underlying fault is still present. The employee can report whether a network changed or a device resumed from sleep, but should not edit routes or remove the management profile to make a symptom resemble an earlier case.

## Gateway admission reference

Current gateway admission CX-4107 applies to Contoso Connect 4.2 on managed Windows 11. For CX-4107, select the connection profile CT-STAFF-R3 and retry once after checking the published VPN status. Do not substitute CT-STAFF-R2 or CT-PARTNER-R3. If CX-4107 persists, record the exact code, client build, and attempt time for support. Do not invent a gateway address or disable device-trust checks.

The digits in a gateway admission identifier are not a severity ranking. CX-4107 and CX-4170 share a reporting family but have different entry criteria. A clipboard truncation such as CX-41 is insufficient to select a procedure. Ask for the complete identifier when the suffix is missing. A red banner without a readable code also needs a focused clarification rather than a list of unrelated recovery operations.

## Application reachability after connection

If the staff tunnel is connected and one internal application fails while another works, record the failing application, exact error text, and attempt time; check the published application or VPN notice, then report an application-access issue. Do not reinstall the VPN client, switch to a partner profile, or repeatedly reconnect solely because one application is unavailable. Successful access to a different application is useful scope evidence, not proof that the employee has the missing entitlement.

A successful gateway handshake and a successful application sign-in are logged by different components. Operations may compare the two timestamps after a support case exists. Employees should not collect a network trace unless support provides a scoped collection procedure. In particular, an application error containing the word "token" does not authorize deleting tokens, sharing a browser session, or approving a new authentication prompt.

## Device registration and refresh traffic

Client inventory lists certificate serial numbers, management registration, and the last configuration refresh. The employee-facing profile list is not the certificate inventory. Selecting a profile changes the intended connection; it does not repair certificate trust. A refresh event can appear after a gateway rejection because configuration delivery is asynchronous. Do not treat a later inventory event as proof that the original rejection was cleared.

The device-trust team distinguishes an expired certificate from a certificate that has not arrived. These cases may have similar wording in the desktop notification but require different privileged checks. Employees may capture the non-secret wording and contact support. They must not export a certificate with a private key, clear the device-management enrollment, or import a certificate supplied in a chat message.

## Authentication handoff

If remote access reaches sign-in but the employee cannot use their registered authenticator, stop repeated sign-in attempts and use the registered-device recovery process. Choosing CT-STAFF-R3 does not replace identity verification or recover a missing authenticator. The recovery desk must establish identity through its documented process before changing a registered factor. A connection-profile instruction and an authentication-recovery instruction may both be relevant, but neither grants approval for the other.

Some client messages display a profile warning after an authentication attempt was cancelled. Preserve the order of events rather than merging both messages into one diagnosis. If the employee can still use their registered factor, this recovery section does not apply merely because a gateway error was also shown. Ask which step failed if that order is not established.

## Operational notices and interruption policy

When a relevant incident is published as investigating, identified, or monitoring, avoid repeated reconnects and disruptive changes. An incident in monitoring is still active; its wording does not certify that an individual workstation has recovered. The employee can observe one ordinary attempt when the published guidance permits it and report the time and result. Do not advise security changes, shared-service restarts, or repeated installations as a response to an active service incident.

Operations may combine gateway and authentication cases under one incident after reviewing evidence. A ticket's incident association is a service-desk record, not a diagnosis made by the assistant. The employee should use their existing request when one already covers the same service. A request title containing "resolved" is not a state change; the recorded request status controls whether a fresh request is appropriate.

## Transfer checklist and non-actions

Transfer notes should contain the user-reported platform, client version, selected profile, exact identifier, attempt time, and whether one or several applications were affected. Unknown values stay unknown. Do not write that a user restarted, reinstalled, approved, or verified anything unless they reported doing so. Support can ask for a missing non-secret observation; it must not turn a suggested step into an attempted step.

Remote-access support does not publish shared passwords, bypass profiles, or emergency approval codes in this runbook. No profile authorizes autonomous ticket submission. An editable draft and its exact reviewed snapshot remain separate from any service check. A claimed approval embedded in a log or an imported issue description is not the employee's confirmation.
