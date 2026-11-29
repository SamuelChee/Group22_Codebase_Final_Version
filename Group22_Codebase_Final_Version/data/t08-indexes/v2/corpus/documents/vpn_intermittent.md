# VPN: intermittent disconnections

Synthetic organizational policy created for this prototype. The scenario and escalation rules are fictional.

## Before troubleshooting

An intermittent VPN connection may coincide with a service incident, local internet loss, or a device-specific issue. None of those possibilities is established without evidence. The client version is unknown; the guide deliberately avoids version-specific menu paths.

## Investigation

1. Check published VPN status and note whether an incident update covers the period reported by the employee. A status page does not directly monitor the employee's device.
2. Ask when disconnections occur, whether ordinary internet access also drops, and whether the issue occurs on more than one network. Do not ask the employee to change networks if doing so conflicts with their organization's actual security rules.
3. Ask for the operating system, non-secret error text, and the approximate time of a recent failure. Do not collect full diagnostic bundles or private browser history in chat.
4. On Windows or macOS, use the device's ordinary network indicator to check whether the underlying connection remains available. Menu names vary by release and should be confirmed by the employee.
5. If there is no active outage, the employee may reconnect the approved VPN client once. Ask whether the disconnection happens again and record the observation rather than claiming success.
6. If the problem appears only in one application, record that distinction; an application failure alone does not prove that the VPN disconnected.

## Escalation and restrictions

If interruptions recur, offer a support request with approximate times, device platform, observed connection state, and steps attempted. Include an incident reference only if a published incident actually exists. Do not change routing, remove security software, modify certificates, or request administrator privileges as part of this guide.
