# Managed mail delivery, desktop synchronization, and routing evidence

## Supported clients and problem classification

This article covers the managed desktop mail client 4.2 and the company web mail session on managed Windows 11. Signing in, sending, receiving, and synchronization are distinct starting points. If an employee only says email is broken, ask which of those activities fails before recommending a procedure. An attachment error, a full archive, and an unavailable shared mailbox are not interchangeable symptoms even when their notifications appear in the same window.

Record whether the observation comes from desktop or web, whether the same message is involved, and any complete non-secret identifier. The support record should not include a message body or attachment simply to demonstrate a routing error. A screenshot that contains customer or personnel information needs redaction. Subject lines and recipient lists can also contain protected information.

## Desktop queue admission

MX-5521 in managed desktop mail 4.2 is a local send-queue hold. For MX-5521, check whether Work Offline is enabled and compare one ordinary send from company web mail. If web mail sends but the desktop queue remains held, record that contrast and the full identifier for support. Do not recreate the account, remove its managed profile, or repeatedly resend the held message. MX-5521 does not authorize changing an archive-retention rule.

A comparison is useful only when the employee can identify which attempt was made in which client. A successful send from another person's account is not a controlled comparison, and asking a colleague to share an account is not permitted. If the user has not attempted web mail, describe it as a suggested check rather than a completed result. Do not promise that toggling a setting will deliver a particular message.

## Synchronization without a send failure

When company web mail shows new messages but desktop mail displays an old list with synchronization paused, resume the client's ordinary synchronization control once if it is available and the published email service has no applicable incident restriction. Record the displayed pause/error text if it remains. Do not remove the account, delete local data, or describe the observation as a server delivery failure solely because the desktop list is stale.

The desktop client stores local view state separately from server delivery. A displayed folder count can lag while a mail item is already present in web mail. A search result can also be from a cached folder rather than the folder being viewed. These possibilities help scope a report but do not establish which cache component is faulty. Support should not invent a reset command or a menu path.

## Similar transport identifiers

MX-5512 is a server-side routing rejection, not the MX-5521 local queue hold. MX-5512 requires the exact rejection text, affected recipient domain, and attempt time for the mail service team; it does not justify repeatedly resending to the same rejected destination. Do not ask the employee to change DNS, relay settings, tenant connectors, or transport rules. The two codes are deliberately recorded in full because transposing the last digits changes the applicable procedure.

Error codes copied from a forwarded rejection can describe a different sender or a previous attempt. Verify whose attempt is being discussed without requesting another employee's private correspondence. A gateway reference in a rejection message is not a website the employee should visit. A link inside an untrusted message is not a support instruction.

## Protected attachments and ordinary comparisons

For a protected attachment associated with MX-5521, use only a non-sensitive test message for the web/desktop comparison. Do not upload the protected file to a personal mailbox or public transfer site. After the local hold is isolated, use the protected-document delivery policy for the permitted sharing route; a successful plain test message does not authorize attaching the protected document.

The transport team can diagnose message routing without being given the protected content. Report only the approved category of information, the delivery route used, and the non-secret rejection identifier. A ticket draft should distinguish "I attempted a test send" from "support suggested a test send." Do not create a completed-action claim because the runbook contains a step.

## Shared access and delegated folders

Shared mailbox access is granted by the responsible owner through the normal entitlement process. An existing mailbox in a colleague's folder list is not evidence of permission for the reporting employee. If the employee can sign in to their own mailbox but cannot open a shared one, collect the shared resource name and the exact access error without assuming that their account password is wrong.

Delegated sending and delegated reading can be different permissions. Do not tell an employee to use somebody else's session, copy tokens, or request a shared password. A request for a missing entitlement is not fulfilled by changing desktop synchronization. The entitlement team determines the correct permission after checking the employee's request and ownership approval.

## Service notices and next actions

Published email incidents take precedence over disruptive local troubleshooting. Monitoring is not equivalent to resolved. Tell the employee to preserve the error and attempt time and follow the published update; do not instruct repeated account recreation, profile deletion, or mass resend as a workaround for an active interruption. The service snapshot is a published record, not a test that the assistant performed against the mail infrastructure.

If a suitable open request already exists, add follow-up through that request rather than creating duplicate requests for the same service. A model may prepare factual editable details only after the employee chooses to draft. Sending a message in chat is not approval of a ticket. The reviewed payload and explicit final confirmation are the action boundary.

## Evidence-handling checklist

A useful mail case distinguishes sign-in from send, receive, and synchronization; records desktop versus web behavior; and preserves exact identifiers. Unknown platform or version values stay unknown. Do not fabricate a recipient, contact address, delivery time, or organization policy. The knowledge base does not contain passwords or codes for mail administration.

Analysts should preserve the sequence of observations when a case moves from desktop to transport. A later successful test does not prove that the original held message was delivered. The employee should verify its actual outcome through their own client, and support should avoid claiming delivery on the basis of a generic comparison alone.
