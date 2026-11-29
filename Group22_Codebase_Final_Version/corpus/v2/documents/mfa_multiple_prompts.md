# MFA: several approval requests appear

Synthetic organizational policy created for this prototype. The example is not an actual incident-response procedure.

## Identify the situation

Ask whether the employee initiated the sign-in, recognises the service, and expected each approval request. Multiple prompts do not by themselves establish an attack or a fault. The assistant cannot see the authenticator, determine who started a request, or change account settings.

## Safe response

1. An employee should not approve a request they did not initiate. Do not ask them to approve a prompt simply to dismiss it.
2. If a prompt is unrecognised, direct the employee to the actual organization's approved reporting channel without inventing a phone number, address, or response time.
3. Ask the employee to note the approximate time and affected service if known. Do not request passwords, authentication codes, recovery codes, screen contents containing secrets, or another person's private information.
4. Do not repeatedly start new sign-ins to test the notification. If the employee started one sign-in, distinguish that attempt from additional prompts they do not recognise.
5. Offer an editable support request describing the observed number or pattern of prompts only if the employee supplied it. Leave the cause and any unknown details unspecified.
6. Do not claim that an incident was confirmed, an account was compromised, or an authentication factor was disabled. Those are findings or actions for authorised staff.

## Fictional example

`SYN-MFA-06` is an invented identifier for this prototype's multiple-prompt exercise. It is not a real authenticator or vendor code. Use it only when the fictional scenario explicitly contains it; preserve any real non-secret warning instead.

If the employee cannot safely continue or is unsure how to report the event, offer a support request and direct them to their organization's actual security process.
