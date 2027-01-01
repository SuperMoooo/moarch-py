# Remote config lives in the database and is edited by a command

`/config/maintenance`, `/app-version`, `/flags` and `/app-info` answer from one
table, a JSON document per row, the shape the Flutter moarch also reads from
Firestore's `config/` collection. Environment variables were the simpler
choice, but turning maintenance on would then need a restart, at the moment a
restart is least welcome.

The documents are changed with `python -m app.modules.remote_config.edit`, run
where the database can be reached, and no endpoint writes them. Generated
projects have no admin role, so a write endpoint would have to trust one
shared secret on the public internet, and whoever held it could switch every
app off. When a project gets admin roles, an endpoint can call the same
`RemoteConfigService`.

Maintenance closes the apps' screens only. The API does not answer 503 during
it, because store webhooks would be lost and the owner could not test the fix.
