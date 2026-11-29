# openfix

This package is an alias. The OpenFix project publishes its code as
[`openfix-cli`](https://pypi.org/project/openfix-cli/), and installing `openfix` installs that:

```bash
pip install "openfix-cli[all]"   # the real package
pip install "openfix[all]"       # the same thing, through this alias
```

Both give you the `openfix` command. OpenFix turns scanner findings into verified fixes, with any model, under
your policy: <https://github.com/markusweldon/openfix>.

This name is held by the OpenFix maintainer so nobody can publish a lookalike package under it.
