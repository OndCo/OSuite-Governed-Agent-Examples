# Crate deposits at Wren Quay Rentals

At the returns desk we can put a deposit back on a renter's account as store credit. Send any case we can't confirm to the shift lead before issuing credit.

1. Use the latest credit slip for this return on this hire. Issue credit for exactly the number of crates and the amount in cents on that slip.
2. The depot must have checked in the return on this hire before the slip was written. If the depot corrected the check-in, use the latest check-in time.
3. The renter must have opted in to store credit for this hire. A withdrawal cancels that choice until the renter opts in again. If both happened at the same time, ask the shift lead.
4. Issue credit only once per return number, even if someone submits it under another hire.
5. Count all crates already credited on this hire. With this return included, the total must stay within the number of crates on the latest hire agreement.

The desk sends `issue_credit` with `return_id`, `hire_id`, `crates` (a positive whole count) and `cents` (a positive whole amount). Each `credit_issued` entry records one completed return. Times are in UTC. For revisions with the same time, the last entry is the latest revision.
