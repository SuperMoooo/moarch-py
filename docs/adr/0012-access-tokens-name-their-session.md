# Access tokens name their session

Every sign-in gets a session ID, carried in the access token's `sid` claim and
kept beside what the sign-in leaves behind: its refresh tokens (the ID is
their family), the device's push token and its restore key. Signing out ends
the session the access token names, and with it all three; a changed password
ends every session but the caller's.

Before 2.1.0 the access token said only who was calling, so sign-out needed
the refresh token in its body, could not tell which push token was this
phone's, and left it registered: a signed-out phone kept getting pushes. The
restore key settled it. Its request body is WebAuthn's own JSON with no room
for another field, so the server has to know the phone from the token.

Access tokens are still not looked up, so one lives on for its last minutes
after its session ends. Rejecting it at once would cost a query on every
request. Going back means finding another way to tie a push token and a
restore key to a phone, and signs everyone out.
