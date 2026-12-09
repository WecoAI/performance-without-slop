# Sandbox notes

PWS uses [bubblewrap](https://github.com/containers/bubblewrap) (`bwrap`) twice: the evaluator runs each
timed process in a sandbox, and the default harness runs the agent in one.

## What bubblewrap needs

- **Unprivileged user namespaces.** Without them the sandbox cannot start, and the evaluator reports
  `sandbox_unavailable`. Some systems switch them off with a sysctl or an AppArmor policy.
- **A normal user, not root.** The evaluator's sandbox needs a user namespace of its own.
- **Not gVisor.** Sandboxed kernels such as gVisor are not supported: the evaluator's process and memory checks read
  `/proc` files that differ there.
- **Docker.** Inside a container the sandbox needs seccomp, AppArmor and the `/proc` masking turned off. For Harbor
  this is the `--unconfined-sandbox` option of [HARBOR.md](HARBOR.md), which also exposes the machine to the
  agent's code.

## Before you run

PWS runs code you did not write. `pws setup` runs each project's build steps and installs its
packages on your machine, with the network and your permissions. A run then executes whatever the agent writes. Use
a disposable VM, or a user account that holds no credentials, and an API key scoped to the benchmark.

## What the agent's code can reach

During an agent run, Pi and every command it runs live in a [bubblewrap](https://github.com/containers/bubblewrap) sandbox
(`pws/goal_sandbox.py`): they see the agent's tree (read-write), the task's Python environment, Pi and
the tools extension (read-only), the system directories `/usr`, `/bin`, `/sbin`, `/lib*` and `/etc` (read-only), and a
private home and `/tmp`. The rest of the machine is not mounted, your home directory included, apart from those
read-only folders when they live there (a uv or Node installation under your home, say). The network is not
isolated, because the agent needs the model endpoint: the agent can also reach the internet, services listening on
this machine and, on a cloud machine, the local network and the metadata service. It can read the API key of its
own run, so use a key scoped to the benchmark.

When the agent's code is measured, the evaluator runs it in its own sandbox (`pws/evaluator/isolation.py`):
no network, and the whole filesystem read-only. That code can therefore read any file your user can read, including
the task's card and workload, while it is measured. What goes back to the agent is whether the check passed, the
ratio and, for a rejected check, up to 300 characters of the reason, which can include output of the measured code.
So treat every file your user can read as readable by the agent.

The project tests run candidate code too: they get a second, smaller sandbox of the harness, with no network,
no key, and only the tree under test and the task's Python environment. The agent's sandbox and the tests' sandbox
drop every capability, and when the harness runs as root (in a container, say) the agent runs as uid 1000 inside a
user namespace where one can be created. `--sandbox none` turns these two off (tests and
debugging): the agent then runs shell commands with your permissions, and a command it left running in the
background can outlive the session. `pws run` prints a warning when the agent is not sandboxed.

The `aide-85` and `pi` harnesses do not sandbox their coding agent: it runs shell commands with your permissions.
