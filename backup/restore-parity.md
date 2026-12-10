Restore the assembly parity checkpoint from a checkout of this backup branch.

```sh
git fetch backup/r322-checkpoint.bundle refs/heads/cad-round-322:refs/heads/restored-r322-base
git bundle verify backup/parity-de8576a.bundle
git fetch backup/parity-de8576a.bundle refs/heads/cad-round-322:refs/heads/restored-r322-parity
git switch restored-r322-parity
git rev-parse HEAD
```

Expected commit `de8576a7edd01164343af5b53880e392a35762b8`. Source STEP, installed runtime and large generated geometry are local test inputs and outputs.
