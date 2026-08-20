# Publishing Lock Hunter v8.0.1 to a fresh GitHub repository

Everything is committed. The only step left is the push, which needs your
GitHub credentials — I don't handle those.

Two things to decide before you start, in section 0. Then it's about ten
minutes.

---

## 0. Two decisions, first

### 0a. The repository name — this one is in the code

`lockhunter/services/updates.py` line 21:

```python
GITHUB_REPO = "ckaralis85-spec/LockHunter"
```

That single line drives three things: the "check for updates" call, the
"releases" link, and the "report a problem" link. **The repo you create must
match it**, or update-checking silently points at a repository that doesn't
exist.

- Naming it `LockHunter` under `ckaralis85-spec`? Nothing to change.
- Naming it anything else? Edit that one line first, then:
  ```cmd
  python tests\test_entrypoints.py
  ```
  It checks the repo name is stated consistently across `updates.py`, the
  version resource and all three READMEs, so it will tell you if you missed
  one. (v7.0.3 shipped `ckaralis85-spec/lock-hunter`, lower-case and
  hyphenated — that's what changed.)

### 0b. Public or private

Public is the point of an open-source lock tool, but you can start private
and flip it later in **Settings → General → Danger Zone → Change visibility**.
Nothing in this repo depends on which you pick.

---

## 1. Get the repository onto your machine

Unzip `LockHunter-v8.0.1.zip`. **Keep the `.git` folder** — that's the whole
repository, 34 commits and a tag. Without it you'd be publishing a folder of
files with no history, and three test suites would stop working (they compare
this tree against the original v7.0.3 commit).

```cmd
cd C:\Users\ckara\Downloads\LockHunter
git log --oneline
git status
```

Expect **34 commits**, the oldest being *"Import Lock Hunter v7.0.3 exactly as
shipped"*, and `git status` reporting a clean working tree.

If `git` isn't recognised, install it from https://git-scm.com/download/win —
defaults are fine.

---

## 2. Tell git who you are (first time on this machine only)

```cmd
git config --global user.name "Chris"
git config --global user.email "you@example.com"
```

Use the email on your GitHub account, or GitHub won't link the commits to you.
If you'd rather not publish a personal address, GitHub gives you a no-reply
one at **Settings → Emails → Keep my email addresses private** — it looks like
`12345678+username@users.noreply.github.com`.

---

## 3. Check what you're about to publish

Worth two minutes before anything becomes public.

```cmd
git ls-files | find /c /v ""
```

**172 files.** Then confirm nothing private is among them:

```cmd
git ls-files | findstr /i "\.db \.log config.json token secret"
```

Should print nothing. Your locks, wish list, settings and API key live in
`%USERPROFILE%\.lockhunter\`, which was never part of the repo.

A third-party API key that a captured Tradera test page had swept up **has
already been removed from the history** — see the commit *"Redact a
third-party key from the history before this is published"*. It was Tradera's,
not yours, and it is gone from every commit rather than merely deleted in a
later one.

---

## 4. Create the empty repository on GitHub

Go to https://github.com/new.

- **Owner**: `ckaralis85-spec`
- **Repository name**: `LockHunter` (or whatever you set in 0a)
- **Description**: *Hunts lock listings across ~48 marketplaces for LPU collectors.*
- **Public** or **Private** — your call from 0b
- **Do NOT tick** "Add a README file", "Add .gitignore", or "Choose a license"

That last point matters. The repo already has all three. Ticking any of them
creates a commit on GitHub that your history doesn't share, and the push in
step 5 is rejected with *"failed to push some refs"*.

Click **Create repository**. Leave the page open — the URL is what you need next.

---

## 5. Push

```cmd
cd C:\Users\ckara\Downloads\LockHunter
git remote add origin https://github.com/ckaralis85-spec/LockHunter.git
git branch -M main
git push -u origin main
git push origin v7.0.3-monolith
```

The second push sends the `v7.0.3-monolith` tag — the last single-file version,
worth keeping as a marker of what the split started from.

**On the credential prompt:** a browser window opens; sign in and authorise.
If you get a username/password box instead, the password field wants a
**personal access token**, not your account password — GitHub stopped accepting
passwords over HTTPS in 2021. Make one at **Settings → Developer settings →
Personal access tokens → Tokens (classic) → Generate new token**, tick the
**repo** scope, and paste it as the password. Windows will remember it.

If it says `remote origin already exists`, you ran the first line twice:

```cmd
git remote set-url origin https://github.com/ckaralis85-spec/LockHunter.git
```

---

## 6. Check it landed

Reload the repository page. You should see the README rendered, 172 files, and
34 commits. Then:

```cmd
git log origin/main --oneline -1
```

That should match your local HEAD.

Also open **Settings → Security → Secret scanning** and turn on **Secret
scanning** and **Push protection** if they're offered. Free on public repos.
It's the automatic version of the check in step 3, for next time.

---

## 7. Publish the .exe as a release

The `.exe` should NOT be committed — it's 33MB of build output, it changes
completely every build, and git stores every version forever. Releases are
where binaries belong.

1. Build it: run **`Install LockHunter.bat`** (or `DEVELOPER ONLY - Build EXE.bat`).
   It refuses to start without the `lockhunter\` folder, and now also imports
   the app once before spending two minutes freezing it — so a half-extracted
   copy tells you, instead of producing an `.exe` that won't open.
2. On GitHub: **Releases → Create a new release**.
3. **Choose a tag → `v8.0.1` → Create new tag on publish**. Target `main`.
4. **Release title**: `Lock Hunter v8.0.1`
5. **Description**: paste the `v8.0.1` entry from section 15 of `README.txt`.
6. Drag `dist\LockHunter.exe` into the attachments box.
7. **Publish release**.

That last step is also what makes the in-app update check work: it asks
`api.github.com/repos/<GITHUB_REPO>/releases/latest`, which only answers once a
release exists.

### Expect a SmartScreen warning

A new unsigned `.exe` with no download history triggers *"Windows protected
your PC"*. The build already does what can be done without a certificate — it
embeds real version metadata, which is why `--write-version-file` runs before
PyInstaller. The warning fades as more people download it. `DEVELOPER ONLY -
Sign EXE.bat` is there if you ever buy a code-signing certificate.

---

## 8. Afterwards

**Every change from here:**

```cmd
python run_tests.py
```

**2,918 checks across 39 suites, 0 failed** is the current state, and it takes
about six minutes. Three of those suites compare this tree against the
original v7.0.3 commit, so they only work in the git clone — not in a copy of
the files. If you ever see `needs the git history (run from the clone)`, that's
what happened.

Then:

```cmd
git add -A
git commit -m "what changed and why"
git push
```

**Bumping the version:** one line, `lockhunter\version.py`. Everything else
reads it — the `.exe` metadata, the update check, `package_release.bat`.
`tests\origin_audit.py` pins it, so it will tell you to re-pin, deliberately.

**If you ever need to undo a push:** don't rewrite published history unless
something secret got out. `git revert <commit>` makes a new commit that undoes
an old one, which is safe for anyone who already cloned.
