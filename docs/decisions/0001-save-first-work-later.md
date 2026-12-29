# 0001. Save first, work later

Date: 2026-12-29

**Situation.** A Shortcut waits for the reply and gives up after a time Apple does not state. Transcribing a voice note takes longer than that, and this machine loses power without warning.

**Choice.** `POST /in/...` checks, writes the body and a record to disk, flushes, and answers 202. A worker does the rest. The record is written last and is the only thing that makes an item exist. Each attempt is counted before it starts; temporary failures are tried again with growing delays, up to 10 times in about 9 hours, permanent ones are parked for the owner.

**Rejected.** A database or a queue server: one more thing to run and to repair, for some tens of items a day. Working inside the request: a time-out on the phone would look like a loss although the work was done, and the owner would send again.

**Cost.** The phone learns that something was saved, not that it was filed. Listing reads every record, which is slow beyond some tens of thousands of items.
