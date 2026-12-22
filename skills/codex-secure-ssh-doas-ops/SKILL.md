---
name: codex-secure-ssh-doas-ops
description: Perform authorized remote Linux or Alpine deployment and maintenance over SSH when login or doas needs interactive authentication, while keeping passwords out of chat, agent-visible tool calls, command arguments, scripts, logs, and captured output. Use for SSH targets where Codex must establish key-based automation, doas reports that a TTY or authentication is required, or an elevated one-shot installer must be run with the user entering the password directly in a visible terminal.
---

# Secure SSH and doas Operations

Keep SSH transport automation separate from privileged authentication. Let the user type passwords only into the native SSH or doas prompt in a visible terminal; never receive or relay the password.

Use after `codex-cloud-ops-intake` has classified the operation and established the approval boundary. This skill carries out only the authorized SSH and doas execution path; it does not broaden the approved target, command, or effect.

## Non-negotiable rules

- Obtain authorization for the remote-changing task before uploading, installing, restarting, or editing the target.
- Never ask the user to paste a password into chat.
- Never place passwords in command arguments, environment variables, files, scripts, process launch arguments, `sshpass`, `plink -pw`, stdin pipes, or captured tool output.
- Never read, print, summarize, or copy private-key contents. Passing an already-approved private-key path to `ssh` or `scp` is acceptable.
- Treat adding a public key to `authorized_keys` as a persistent security change. Explain it and obtain approval before doing it.
- Do not create a broad temporary `NOPASS` doas rule merely to automate a task. Prefer one interactive elevation of a transparent one-shot script.
- Do not assume doas authentication persists across SSH sessions or TTYs.
- Preserve host-key checking. Do not use `StrictHostKeyChecking=no` as a convenience.

## 1. Separate the two authentication layers

Diagnose SSH login and privilege elevation independently.

`-i` alone does not prove which key authenticated. When approval requires one particular key, use the same `-i` and `-o IdentitiesOnly=yes -o PreferredAuthentications=publickey -o ControlPath=none` for both probes, launch and polling. If effective settings include other keys or certificates, use an approved dedicated configuration preserving host verification and routing. Stop if the specified identity cannot be isolated.

Test noninteractive SSH first:

```powershell
ssh -i "<private-key-path>" `
  -o BatchMode=yes `
  -o ConnectTimeout=7 `
  -o StrictHostKeyChecking=yes `
  <user>@<host> hostname
```

Interpret the result:

- Success: SSH automation is ready. Continue to the doas probe.
- `Permission denied`: the public key is not accepted. Use the public-key registration path below or ask the user to operate an interactive SSH session.
- Host-key error: stop and reconcile the expected fingerprint or known-host entry. Do not bypass it.

Probe doas without prompting:

First verify the trusted host and login environment, root ownership and permissions of `/usr/bin/doas`, `/usr/bin/env`, `/bin/sh` and their resolved paths and parents. Require a trusted administrator-controlled chain with no untrusted write access or startup code. Stop before prompting for credentials if any part cannot be established. The builder and probe use the same absolute doas path. This example requires these paths. Do not substitute a PATH lookup.

```powershell
ssh -tt -i "<private-key-path>" `
  -o BatchMode=yes `
  -o StrictHostKeyChecking=yes `
  <user>@<host> "/usr/bin/doas -n /bin/true"
```

Interpret the result:

- Success: noninteractive elevation is already authorized for this command.
- `a tty is required`: use `ssh -tt` for privileged execution.
- `Authentication required`: keep key-based SSH, but arrange a visible terminal for the user to enter the doas password.

## 2. Establish key-based SSH without exposing the login password

Prefer an existing dedicated key. List key filenames if needed, but do not open private keys.

If the remote host does not accept the key, ask the user to run a local command that pipes only the public key into the native SSH prompt. State that this permanently updates `authorized_keys`.

Example for PowerShell:

```powershell
Get-Content "<public-key-path>" |
  ssh <user>@<host> 'umask 077; mkdir -p ~/.ssh; cat >> ~/.ssh/authorized_keys; chmod 700 ~/.ssh; chmod 600 ~/.ssh/authorized_keys'
```

The user enters the SSH password locally. The agent never sees it. Re-run the `BatchMode=yes` probe afterward.

If the BatchMode probe still fails or key registration is declined and no existing approved key works, stop. Do not proceed to launch or polling without the separate authenticated channel.

## 3. Build a transparent one-shot privileged script

When doas needs a password, consolidate the authorized privileged work into one reviewable script rather than triggering many prompts.

The script must:

- start with `set -eu`;
- assert the expected hostname, required files, service state, and safety gates before mutation;
- use explicit absolute paths for sensitive targets;
- avoid reading or printing secrets and configuration contents not required for verification;
- stage changes safely before persistence when the target supports it;
- leave risky capabilities disabled unless the user explicitly authorized them;
- verify the integrated result;
- exit nonzero on any failed check. The verified launcher owns the success marker.

Example skeleton:

```sh
#!/bin/sh
set -eu

umask 077

[ "$(hostname)" = "<expected-hostname>" ]
[ -f "<required-file>" ]

# Authorized install or maintenance steps go here.

<service-status-check>
```

Review the complete non-secret UTF-8 script with LF endings and no BOM, check syntax and record its SHA-256 independently before launch. Use [the offline command builder](scripts/new-verified-doas-command.ps1) with PowerShell 7.3+ for small scripts safe to expose in process arguments. Base64 is public text. Never include credentials, private configuration, sensitive output or mutable unverified dependencies. If unsuitable or blocked by doas policy, stop and use a separately authorized, administrator-provisioned root-owned runner with equivalent verification. Do not weaken policy or fall back to executing a user-writable script.

Confirm a trusted root-owned `/run` parent without writable or linked components, a root doas target, trusted system utilities and a POSIX remote shell. Review the builder too. It creates a fresh root-owned work directory, decodes the supplied bytes there and checks the pinned digest and syntax after elevation. Only the verified private copy runs. On success only the outer directory becomes traversable for observing the marker. The work directory stays mode 0700. Include these temporary artifacts in the authorized scope.

## 4. Run doas in a visible user-controlled terminal

Use a native visible terminal because the user must see and control the password prompt. On Windows, launching PowerShell with `Start-Process` is appropriate for this interactive case.

In that terminal, set the reviewed local file and skill paths, the previously recorded digest and the approved SSH destination and key path. Validate the destination as a single user@host operand. Use a fresh command per attempt. Never recompute the approved digest from the current file during launch. Do not log the generated command. Stop on any error.

```powershell
& {
$ErrorActionPreference = 'Stop'
$PSNativeCommandArgumentPassing = 'Standard'
$PSNativeCommandUseErrorActionPreference = $false
if ($approvedDestination -cnotmatch '\A[a-zA-Z0-9_][a-zA-Z0-9_.-]*@[a-zA-Z0-9_][a-zA-Z0-9_.-]*\z') { throw 'Check SSH destination' }
$launch = & "$skillDir/scripts/new-verified-doas-command.ps1" `
  -ReviewedBytes ([IO.File]::ReadAllBytes($reviewedFile)) -ExpectedSha256 $approvedDigest
Write-Host "Check directory from the separate channel: $($launch.Directory)"
ssh -tt -i $keyPath -o BatchMode=yes -o ConnectTimeout=7 `
  -o StrictHostKeyChecking=yes $approvedDestination $launch.Command
if ($LASTEXITCODE -ne 0) { throw "SSH or remote launch failed ($LASTEXITCODE). Reconcile before retry." }
}
```

Before opening the terminal, tell the user:

- which window will appear;
- that the prompt is the remote doas prompt;
- to type the password there, not in chat;
- that the agent cannot see the input.

If no GUI or visible-terminal mechanism is available, give the exact command to the user and wait for confirmation. Do not downgrade to password capture.

## 5. Observe completion through a separate key-based channel

Do not scrape the interactive terminal for credentials or rely only on its process exit. Poll the non-secret success marker over the already-working key-based SSH connection:

```powershell
# Use the same validated destination, key and printed directory for this attempt.
& {
    $ErrorActionPreference = 'Stop'
    $PSNativeCommandUseErrorActionPreference = $false
    if ($approvedDestination -cnotmatch '\A[a-zA-Z0-9_][a-zA-Z0-9_.-]*@[a-zA-Z0-9_][a-zA-Z0-9_.-]*\z') { throw 'Check SSH destination' }
    if ($verifiedDirectory -cnotmatch '\A/run/codex-[a-f0-9]{32}\z') { throw 'Invalid run directory' }
    ssh -i $keyPath -o BatchMode=yes -o ConnectTimeout=7 -o StrictHostKeyChecking=yes `
      $approvedDestination "test -f $verifiedDirectory/success"
    switch ($LASTEXITCODE) {
        0 { 'Marker present. Verify the actual result.' }
        1 { 'No visible marker yet.' }
        255 { throw 'SSH connection failed. Remote state unknown.' }
        default { throw "Probe failed ($LASTEXITCODE)" }
    }
}
```

Set a deadline before launching, aligned with the approved maintenance window. Check at modest intervals while the terminal is active. Stop on a launch error, connection error or timeout. An absent marker is inconclusive. Never retry until the prior process and real effects have been reconciled using independent, authorized read-only checks. Never collect terminal input.

After the marker appears, independently verify the acceptance criteria: service status, network state, process liveness, persistence, safety gates, uptime, and bounded recent logs.

## 6. Handle follow-up elevation safely

If verification finds a problem requiring another privileged change:

1. Explain the evidence and proposed narrow remediation.
2. Create a second small, reviewable script.
3. Review the new bytes, record their digest and rebuild the verified command.
4. Open a new visible `ssh -tt ... /usr/bin/doas /usr/bin/env -i /bin/sh -c ...` session.
5. Expect another password prompt.
6. Poll a distinct success marker and re-verify.

Do not reuse or cache the password, and do not broaden doas policy to avoid the second prompt.

## 7. Finish cleanly

- Remove local temporary scripts created solely for the operation.
- Report the temporary directory. Leave it for normal volatile `/run` cleanup unless separate cleanup is authorized.
- Leave the user's visible terminal open when its output is useful for review; tell the user it can be closed afterward.
- Report what changed, what was verified, which safety gates remain disabled, and any residual issue.
- Classify readiness honestly. Successful installation does not erase an external HTTP, DNS, network, or application failure found during verification.
