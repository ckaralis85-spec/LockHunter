# Pushing this to github.com/ckaralis85-spec/LockHunter

The repository is complete and committed — 14 commits and a tag. The only
step left is the push, which needs your GitHub credentials. I could not do it
from here: this sandbox's GitHub access is broken (the credential proxy
returns HTTP 502 and `git ls-remote` cannot authenticate), and I would not
handle your token in any case.

## 1. Unzip

Unzip `LockHunter-repo.zip` into `C:\Users\ckara\Downloads\`. You should end
up with `C:\Users\ckara\Downloads\LockHunter\` containing `lock_hunter.py`,
`lockhunter\`, `tests\`, and a `.git` folder.

## 2. Check it arrived intact

```cmd
cd C:\Users\ckara\Downloads\LockHunter
git log --oneline
git status
```

`git log` should show 14 commits, the oldest being *"Import Lock Hunter v7.0.3
exactly as shipped"*, and `git status` should say the working tree is clean.

## 3. Create the empty repo on GitHub

Go to https://github.com/new and create **LockHunter** under
**ckaralis85-spec**. Do **not** tick "Add a README", ".gitignore" or a
licence — the repo already has all three, and an initialising commit would
force you to merge before you can push.

Choose Private or Public there. I have not assumed either. Private is the
easy default; you can flip it to public whenever you like, and flipping the
other way is much harder once it has been indexed or forked.

## 4. Push

```cmd
cd C:\Users\ckara\Downloads\LockHunter
git remote add origin https://github.com/ckaralis85-spec/LockHunter.git
git push -u origin main
git push origin v7.0.3-monolith
```

The second push sends the tag marking the pre-refactor baseline, which is the
point every later phase is measured against.

If `git push` asks for a password, use a Personal Access Token rather than
your account password — GitHub stopped accepting passwords over HTTPS in 2021.
Settings → Developer settings → Personal access tokens.

## 5. Confirm it works on your machine

```cmd
cd C:\Users\ckara\Downloads\LockHunter
python run_tests.py
```

Expect **2131 checks passed, 0 failed, across 33 suites**, in about four
minutes. On Windows you may see some suites SKIP rather than run — that is
the runner reporting a missing prerequisite (node or playwright for the
browser suites) and is not a failure. `python run_tests.py --list` shows what
each one needs.

Then the build, which is the one thing I could not test at all:

```cmd
"DEVELOPER ONLY - Build EXE.bat"
```

Watch for two things specifically, because this is the part of the refactor
with no test coverage in my environment:

1. **The .exe has the LPU icon.** `--extract-icon` no longer reads its own
   source file, it imports `lockhunter\assets.py`. It is verified byte-for-byte
   against a golden file by `tests\test_entrypoints.py`, but PyInstaller is
   not installed in my sandbox, so no actual build has been produced.
2. **The .exe carries version metadata.** Right-click `dist\LockHunter.exe` →
   Properties → Details should show 7.0.3. `package_release.bat` now reads the
   version from `lockhunter\version.py` instead of `lock_hunter.py`.

If either is wrong, say so and I will fix it — those are the two places the
package split could plausibly have broken the build without any test noticing.

## What is NOT in this repo, on purpose

`lock_hunter_5.0.2.py` and `lock_hunter_SCHEDULER_backup.py`. Both embed LPU's
Firebase Web API key, which v7.0.1 removed deliberately after LPU asked
third-party tools to stop reading their database. Publishing them would undo
that. They are untouched on the machine they came from; if you want them kept,
keep them somewhere private rather than in a repo that may go public.
