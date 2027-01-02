# Taking part

V.O.I.D. is made by one person, [SP4C3GH0ST](https://github.com/SP4C3GH0ST). What helps most is telling what happens on your PC, because it was built and tested on a single one.

## Something does not work

Open a [report](https://github.com/SP4C3GH0ST/V.O.I.D.-AI/issues/new?template=bug.yml). It asks for what is needed: what you did, what happened, and your PC. This gives you most of it, and changes nothing:

```powershell
powershell -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\doctor.ps1
```

Look through what you paste: logs in `%LOCALAPPDATA%\VOID\logs` can contain names of apps and files.

**A weak spot in security** does not belong in a public report. [Report it in private](https://github.com/SP4C3GH0ST/V.O.I.D.-AI/security/advisories/new). [`SECURITY.md`](SECURITY.md) lists what is known already.

## It works on a PC that was not tested

That is worth a [report](https://github.com/SP4C3GH0ST/V.O.I.D.-AI/issues/new?template=pc.yml) too: cards by AMD or Intel, an NVIDIA card with 8 GB, or a PC that had none of the needed programs. [`docs/HARDWARE.md`](docs/HARDWARE.md) says what was measured so far.

## An idea

Open an [idea](https://github.com/SP4C3GH0ST/V.O.I.D.-AI/issues/new?template=idea.yml) and say what you want to get done, not only how. [`docs/ROADMAP.md`](docs/ROADMAP.md) shows what is planned.

## Changes to the code

1. **Ask first,** in an issue. Not every change is taken, and it would be a pity about your work.
2. Keep to one thing. Say what was wrong before, and how you know that it is right now.
3. Run the checks. GitHub runs the same ones:

   ```powershell
   powershell -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\test.ps1        # lint, types, unit and database tests
   powershell -NoProfile -ExecutionPolicy RemoteSigned -File .\scripts\test.ps1 -Ui    # also the tests in the real window
   ```

4. Leave out keys, personal details, and files you may not pass on. Name parts made by others, with their licence, in [`docs/THIRD_PARTY.md`](docs/THIRD_PARTY.md).
5. These rules hold for every change:
   - Nothing leaves the PC that its owner did not ask for.
   - No tool of a model may reach permissions, approvals, updates or the files of V.O.I.D. itself.
   - It works with any open model and on any PC above the minimum. Nothing is made for one model, one app or one person.

[`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) explains how the parts fit together, [`docs/OPERATIONS.md`](docs/OPERATIONS.md) how to run them.

## The licence of what you send

V.O.I.D. is free for noncommercial use, and its owner decides about everything else ([`LICENSE.md`](LICENSE.md)). By sending a change you confirm that it is yours to give. You keep the rights to it, and you allow SP4C3GH0ST to use it, change it and pass it on under this licence and under any other one, also a commercial one, without payment and for good.
