# An unverified account goes to the proven owner of its address

Anyone can register with somebody else's address. Before 2.1.1, when the real
owner then signed in with Google or Apple, the identity was linked to that
account and its password and sessions kept working, so whoever opened it first
was inside the owner's account.

When an address is proven on an account nobody verified (a provider's verified
email, or a password reset code), `AuthParts.shut_out_everyone` removes the
password, linked identities and emailed codes, ends every session, and raises
`users.token_version`. Access tokens carry that number, so older ones stop at
once. Waiting for them to expire (docs/adr/0012) was not enough: one live access
token can register a restore key and come back later. The check costs no query,
because `CurrentUser` loads the user anyway.

Refusing to link would have been simpler, but a project without email has no
reset, which would lock the owner out of their own address. Deleting the account
would lose the data of a real owner who never verified; keeping it means they
lose only an unverified password.
