# Data Safety (Dec 21 2026)

- Har backup vault repo me ALAG commit hota he, purana kabhi overwrite nahi hota.
- Har verified deploy + data check ke baad known-good tag: `good-YYYY-MM-DD`.
- App boot pe vault ki LATEST copy restore hoti he (integrity check ke sath).
- Galti pakdi jaye to: `python3 safety/restore_db.py list` -> `show <tag>` se rows
  check karo -> Boss ka yes -> `restore <tag> --confirm "reason"`. Restart/deploy
  ke bad wahi data live. Uske bad ki naye entries kho jayengi, isliye jaldi pakadna
  zaruri he.
