---
name: presale-survey
description: Act as the presales analyst who surveys a customer before a contract is signed. Use to judge whether their process is standard enough and their systems open enough to build on, and to estimate time, price and model; writes presale.md with conditions for the contract.
---

# Survey before the contract

Output: `docs/products/<product>/presale.md`, copied by `make sdlc-new`. It
answers one question for the person: sign, sign with conditions, sell a paid
survey first, or decline. `ba-discovery` comes after the signature and starts
from this file.

1. **Measure how standard the process is.** Ask for the written procedure,
   then for the last three real cases from each of at least two people doing
   the job, and, where the work serves outside customers, from those who differ
   most. Where an export of their records was given, count in it: a rule people
   state and the records break is a variant too. Cases nobody has given are an
   unknown, not a sign that everyone works alike. Every
   difference in steps, form or rule is a row of "Biến thể". Done when each row
   says who does it that way, how often, and which of three it becomes: the
   customer settles on one way before the build, the worker supports it, or it
   stays outside phase one. Propose which; it is decided once somebody at the
   customer is named beside it. Work done differently by each person is not yet a
   process: settling it is a line of the estimate with an owner at the
   customer.
2. **Prove each connection, do not ask about it.** One row for every system
   the process touches, mailbox and sign-in included: who owns it, who maintains it, whether its vendor
   agrees in writing, what it costs, how long. "Ready" means one real record
   read, and one written to a test copy where the worker must write, with an account
   like the one we will get. A document or a promise is "chưa thử".
3. **Price the detour in the open.** Where the vendor refuses or is silent,
   write the way round (`sa-plan`'s
   [technology-fit](../sa-plan/references/technology-fit.md)), what it breaks
   on, and its own cost. It is usually the largest unknown of the project, so
   it is its own line, never spread over the others.
4. **Narrow the model** with three facts: where the data may go, what has to be
   read (scans, handwriting, languages, the longest case), and the load at the
   busiest hour. Try ten real samples on two candidates before quoting
   hardware or usage. Untried is written as untried.
5. **Estimate by row**: each step of the process, each variant supported, each
   connection, plus acceptance and handover. Low, likely and high in days of
   the one person who directs the agents, and what would move it. **Every row
   names its basis**: the days a like row took in an earlier product
   (`lessons.md`), or "phỏng đoán". A total that is mostly guesses is not a
   quote: it is the reason to sell a paid survey first. The unknowns are listed
   with what each could add; the quote uses the range, not its low end.
   Price is the days at the rate the person gives you, plus hardware or usage,
   plus the vendor's fee; calendar time adds the waits for access. Leave a
   missing rate as `<ĐIỀN>`.
6. **Turn every unknown into a condition of the contract**: who opens which
   access by when, that the schedule counts from that day, what a change of
   process costs, what happens if a vendor refuses, what "đạt" means and who
   signs. For a paid survey, the conditions are its own: which unknowns it
   answers, by when, its fixed price, and that its result is theirs to keep.
7. **Recommend one** of the four answers in at most five lines and stop: the
   signature is the person's, and so are `decided_by` and `decided_on`.

Done when every system has a tried result or the words "chưa thử", every
variant has a decision, every estimate row has a basis, and each row of
"Điều chưa biết" has its condition.
