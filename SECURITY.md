# Security policy

## Supported versions

The latest version on [PyPI](https://pypi.org/project/moarch-py/) gets security
fixes. Upgrade with `uv tool upgrade moarch-py`, then run `moarch-py update` in
your projects to bring fixes to the generated files.

## Report a vulnerability

Issues here are public, so keep the details out of them. Open an
[issue](https://github.com/SuperMoooo/moarch-py/issues) that says only that you
found a vulnerability, and the maintainer will agree a private way to send the
rest: the version you used, what an attacker can do, and the steps to reproduce
it.

This covers the `moarch-py` command and the code it generates. For a
vulnerability in a package a generated project depends on, report it to that
package.
