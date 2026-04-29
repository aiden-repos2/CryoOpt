# Ubuntu package checks

Build the isolated test image from the repository root.

```sh
docker build -t cryoopt-ubuntu-check tools/linux
mkdir -p out/ubuntu-312
git archive HEAD | docker run --rm -i \
  --mount "type=bind,source=$PWD/out/ubuntu-312,target=/output" \
  cryoopt-ubuntu-check 3.12 "$(git rev-parse HEAD)"
```

Use a new directory for each run. Repeat with Python 3.13. The container
runs core tests, installs the packages in clean environments and exercises
the reference calculation. GUI checks use the separate desktop image.
