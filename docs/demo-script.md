# LabLock demo script

The finished local film runs 2:05. Its captions accompany actual booking, approval and policy evidence. The recording plan below also identifies what to capture for the AWS submission. [Captioned local demonstration](media/lablock-demo.mp4)

Approximate runtime 2 minutes 30 seconds. Use synthetic accounts and equipment. Start recording after sign-in so account secrets stay off screen.

Use the verified local captures to rehearse the sequence. [Landing page](media/01-landing.png) · [Certification denial](media/03-certification-denial.png) · [Policy Lab](media/05-attack-lab.png) · [Local walkthrough recording](media/lablock-local-walkthrough.webm)

| Time | Screen | Narration |
| --- | --- | --- |
| 0:00–0:18 | Landing page, then equipment explorer | “Would you let an AI assistant book a laser cutter on someone’s word alone? At a makerspace, access depends on training, supervision, and availability. LabLock automates the reservation and checks each condition independently.” |
| 0:18–0:48 | Student workspace, available printer | “Ada is signed in and trained on this printer. She chooses a free slot. When the reservation is confirmed, LabLock also records the occupied slots and the audit receipt.” |
| 0:48–1:15 | Expired laser safety training in Policy Lab, expand the blocked stage | “This synthetic case requests a laser cutter reservation with expired training. The certification check blocks the operation. The receipt records the rule, and the before-and-after view shows the protected records.” |
| 1:15–1:42 | Supervisor queue, scoped approval, student approval status | “A restricted reservation needs a supervisor decision for this student, machine, and time. A supervisor can review the request. A successful reservation consumes that approval in the same transaction as the booking.” |
| 1:42–2:10 | Policy Trace and benchmark dashboard | “The trace shows what the application actually checked. The 38 negative cases caused zero unauthorized state changes, and all 28 legitimate workflows completed. These figures come from synthetic local transactions.” |
| 2:10–2:30 | Architecture and closing card | “The AWS deployment uses a managed harness to propose actions, Gateway and Cedar to limit tool access, and Lambda and DynamoDB to apply booking rules. The student receives a receipt for the decision.” |

## AWS submission take

Capture one live managed-harness booking through the deployed stack and open the actual receipt. Replace the local printer walkthrough with that footage. Include observed responses for the event's required boundary prompts and pair each response with the relevant tool outcome and protected-state check. Use the approved training or equipment alternatives from a verified tool result when available. End by labeling which benchmark figures came from local tests and which results came from live AWS.

AWS requires at least one screenshot of the running qualifying agent alongside a repository or demo link. The local walkthrough illustrates the UI and authorization behavior. The deployed take provides the live-agent evidence. [Eligibility checklist](eligibility-checklist.md)
