---
name: uat-handover
description: Prepare and run customer acceptance for verified specs. Use to write uat.md, the script a customer follows, the acceptance record, or the list of what a handover must contain.
---

# Hand over for acceptance

Output: `docs/products/<product>/uat.md`, and the SRS from
`make sdlc-srs NAME=<product>`.

1. **Write the script from the specs**, one `UAT-` row per thing the customer
   should see: the steps they press, in the words on the screen, with the data
   to use. Cover every live requirement; one row may cover several.
2. **Rehearse it** on the acceptance environment as the customer's role, with
   the customer's kind of data. Read each switch as it is **in force for
   this tenant** on that environment: a default in the repository does not
   reach a tenant with its own version. Everything that fails here is a ticket, not a
   surprise in the meeting.
3. **Agree the rules before the meeting**: what counts as passed, how many
   minor faults may stay open and until when, who signs.
4. **Let the customer press.** Record their result and name in the row, as
   they say it. "không đạt" is a ticket when the spec says otherwise, and a
   change request when it does not: show the requirement's source.
5. **Hand over**: signed SRS, acceptance record, user guide, operations guide,
   accounts and secrets through a safe channel, backup and restore shown once,
   who to call.

Done when every row has a result and a name, and each open item has an owner
and a date.
