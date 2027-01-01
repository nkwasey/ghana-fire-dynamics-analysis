# Computational environment

Use one Conda environment for each working copy. The [environment specification](../environment.yml) selects Python 3.13, Node.js 24, JupyterLab, the scientific libraries and the testing tools. Install SaTScan 10.3.3 separately. Use Bash and the Linux installation of Conda inside WSL.

## Storage and workspace

The active-fire processing files alone occupied about 9.7 GiB in a full study run. This excludes the acquisition cache, annual archive, merge products, environment and analytical outputs. A complete analytical input package can occupy about 8 GiB after extraction and require roughly the same space again when copied into the analysis. These are planning estimates. Allow additional space for temporary files and retained runs.

Run the appropriate source audit from the [README](../README.md) before installation. Check the active filesystem from the repository root.

```bash
findmnt -T .
df -h .
python -I -B tools/check_workspace.py
```

The probe creates temporary files and checks permissions, replacement and cleanup. Resolve any failed operation using [troubleshooting](troubleshooting.md). Choose a short path that both the analysis and SaTScan can access.

## Installation and identity

Follow the README to create the environment and install the four local packages in editable mode. For a later session in the same checkout, reactivate the environment and check its origin.

```bash
conda activate ghana-fire-dynamics
python --version
node --version
python -m pip check
python tools/qualify_source_checkout.py --origins-only
python tools/preflight_environment.py --timeout-seconds 90 --kernel-timeout-seconds 90
jupyter kernelspec list
```

Confirm that all imports come from this checkout. An environment can have compatible dependencies while pointing to another project. The preflight checks the kernel by launching a temporary session. It makes no assertion about the security of later interactive sessions.

After registering the kernel, confirm its interpreter.

```bash
python -c "import sys,pathlib; from jupyter_client.kernelspec import KernelSpecManager; k=KernelSpecManager().get_kernel_spec('ghana-fire-dynamics'); print(k.argv[0]); raise SystemExit(pathlib.Path(k.argv[0]).resolve()!=pathlib.Path(sys.executable).resolve())"
```

A non-zero exit means the selected kernel and active Python differ. Recreate the kernel in the intended environment. Keep non-editable distribution tests in a separate environment as described in [testing](testing.md).
