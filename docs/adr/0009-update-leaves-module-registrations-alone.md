# `update` leaves the files `create module` edits alone

`moarch-py update` refreshes a generated file by rendering it again for the
project's current options and anchor snippets, which is everything the catalog
knows. `api/v1/router.py` and `db/models.py` also carry lines that
`create module` and `create model` added, and the manifest records modules but
not models, so a fresh render would drop registrations. `update` therefore
refreshes catalog files only and lists those two files, and every file inside a
module, as kept: `create` adds lines to them.

The alternative was replaying every module and model registration onto the
fresh render. That needs the manifest to start recording models, and projects
made before that change would be rebuilt without theirs, silently. Reversing
this decision means adding that record first.
