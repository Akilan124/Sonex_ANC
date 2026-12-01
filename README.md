# Sonex_ANC

**PC ↔ ESP32 speech noise-reduction pipeline.**
A laptop records audio, splits it into overlapping frames, streams the frames to an ESP32 over a serial (USB) link, receives the processed frames back, rebuilds the full signal with overlap-add, and saves/plays the cleaned audio.

This repository contains the **PC-side Python code**, a set of **hardware/serial test scripts**, and the **recorded WAV results** from test runs.

---

## Table of contents

1. [How it works](#how-it-works)
2. [Repository structure](#repository-structure)
3. [Requirements and setup](#requirements-and-setup)
4. [Quick start](#quick-start)
5. [Main programs](#main-programs)
   - [`fast_esp32_audio.py`](#fast_esp32_audiopy)
   - [`esp32_noise_reduction.py`](#esp32_noise_reductionpy)
6. [Test / diagnostic scripts](#test--diagnostic-scripts)
7. [Audio (WAV) files](#audio-wav-files)
8. [Serial protocols](#serial-protocols)
9. [Configuration reference](#configuration-reference)
10. [Signal-processing details](#signal-processing-details)
11. [Troubleshooting](#troubleshooting)
12. [Known limitations and next steps](#known-limitations-and-next-steps)

---

## How it works

```
 Laptop microphone
        │  (sounddevice, 16 kHz, mono)
        ▼
 Python script ── split into overlapping frames ──►  ESP32  (USB serial)
        ▲                                               │
        │◄──────────── processed frames ◄───────────────┘
        ▼
 Overlap-add reconstruction (Hann window)
        ▼
 DC removal → normalisation / volume boost → save .wav → play back
```

The session has two phases:

1. **Noise estimation.** The first part of every recording is meant to be silence (background noise only). Those frames are sent to the ESP32 with the `N` command so it can build a noise profile.
2. **Processing.** The full recording is then sent frame by frame with the `P` command. For every frame sent, the ESP32 returns one processed frame.

The PC handles recording, framing, packetising, checksums, reconstruction and saving. Which processing the ESP32 applies to each frame is defined by the ESP32 firmware (see [Known limitations](#known-limitations-and-next-steps)).

---

## Repository structure

```
Sonex_ANC/
├── fast_esp32_audio.py              # Main program (v1): 4 s recording, FFT 512, voice boost, auto-numbered output files
├── esp32_noise_reduction.py         # Main program (v2): "high quality" version, 6 s, FFT 1024, framed packets + checksums
│
├── audio_test.py                    # Test 1: microphone + speaker only (no ESP32)
├── serial_test.py                   # Test 2: serial "hello" handshake with the ESP32 (strict, with SUCCESS/FAIL)
├── p32_test.py                      # Test 2b: simpler serial "hello" test (prints the raw reply)
├── test_esp32.py                    # Test 3: send one silent 512-sample frame, expect an ACK
├── mic_esp32_test.py                # Test 4: send one real microphone frame, expect an ACK
│
├── Original_Audio.wav               # Raw recordings produced by fast_esp32_audio.py
├── Original_Audio_1.wav
├── Original_Audio_2.wav
├── Clean_Audio.wav                  # Processed/enhanced results produced by fast_esp32_audio.py
├── Clean_Audio_1.wav
├── Clean_Audio_2.wav
├── ESP32_HighQuality_Clean_Voice.wav  # Output of esp32_noise_reduction.py
├── Original_Voice.wav               # Earlier test recording (not produced by a script in this repo)
└── ESP32_Clean_Voice.wav            # Earlier processed result (not produced by a script in this repo)
```

---

## Requirements and setup

**Hardware**

- A laptop/PC with a working microphone and speakers.
- An ESP32 board connected over USB, flashed with compatible firmware (see [Serial protocols](#serial-protocols)).

**Software**

- Python 3.8+
- Python packages:

```bash
pip install numpy sounddevice pyserial scipy
```

| Package | Used for |
|---|---|
| `numpy` | Frame buffers, Hann window, overlap-add, level calculations |
| `sounddevice` | Recording from the microphone and playing audio back |
| `pyserial` (`import serial`) | Serial communication with the ESP32 |
| `scipy` | Writing WAV files (`scipy.io.wavfile.write`), used by `fast_esp32_audio.py` |

The standard-library modules `time`, `struct`, `os` and `wave` are also used.

**Set your COM port.** Every script that talks to the ESP32 has `PORT = "COM5"` near the top. That is a Windows port name. Change it to match your machine:

- Windows: `COM3`, `COM5`, …  (check Device Manager → Ports)
- Linux: `/dev/ttyUSB0` or `/dev/ttyACM0`
- macOS: `/dev/cu.usbserial-XXXX`

---

## Quick start

Run the tests in order, from the simplest to the full pipeline. If one fails, fix it before moving on.

```bash
python audio_test.py            # 1. mic + speaker work?
python serial_test.py           # 2. ESP32 answers on the serial port?
python test_esp32.py            # 3. ESP32 accepts an audio frame?
python mic_esp32_test.py        # 4. live mic audio reaches the ESP32?
python fast_esp32_audio.py      # 5. full noise-reduction run
python esp32_noise_reduction.py # 6. full high-quality run
```

For the full runs: press ENTER, stay **silent** for the first seconds (noise measurement), then **speak** normally.

---

## Main programs

### `fast_esp32_audio.py`

The first complete pipeline. Records, sends to the ESP32, rebuilds, boosts the volume, saves both original and cleaned audio, and plays both back.

**Key settings**

| Setting | Value | Meaning |
|---|---|---|
| `PORT` | `"COM5"` | Serial port of the ESP32 |
| `BAUD` | `115200` | Serial speed (must match the firmware) |
| `FS` | `16000` | Sample rate (Hz) |
| `RECORD_SECONDS` | `4` | Total recording length |
| `NOISE_SECONDS` | `1` | Length of the initial "silence" used for the noise profile |
| `FFT_SIZE` | `512` | Frame length in samples (32 ms) |
| `HOP_SIZE` | `256` | Step between frames (50 % overlap) |
| `VOICE_BOOST` | `1.8` | Extra gain applied after processing |
| `TARGET_PEAK` | `0.95 × 32767` | Peak level the output is limited to |
| `PLAY_ORIGINAL` / `PLAY_CLEAN` | `True` | Whether to play each recording back |

**Step by step**

1. **Choose output names.** `get_unique_filename()` produces `Original_Audio.wav` / `Clean_Audio.wav`, and if they exist already, `_1`, `_2`, … so **earlier runs are never overwritten**. Files are saved next to the script.
2. **Record** 4 s of 16-bit mono audio, then save the original immediately (so it is safe even if the ESP32 later fails) and play it back.
3. **Frame the signal** with `make_frames()`: windows of 512 samples every 256 samples. A 4 s recording gives **249 frames**; the first 1 s gives **61 noise frames**.
4. **Connect** to the ESP32. If the connection fails, the script says where the original recording was saved and exits.
5. **Noise estimation.** Sends `N` + the number of noise frames (`uint32`, little-endian), waits for `R`. Then sends each noise frame (1024 raw bytes) and waits for `A` after each one, and finally for `R`.
6. **Processing.** Sends `P` + total number of frames, waits for `R`. For every frame: send 1024 bytes → read 1024 processed bytes (20 s timeout) → send `A`. At the end the ESP32 sends `D`.
7. **Reconstruct.** Overlap-adds the returned frames and divides by the accumulated Hann-window sum, then removes the DC offset.
8. **Enhance.** Normalises to the target peak, multiplies by `VOICE_BOOST`, limits the peak again, clips to the int16 range.
9. **Save and play** the cleaned audio as `Clean_Audio*.wav`.

### `esp32_noise_reduction.py`

The "high quality" version. It uses longer frames (better frequency resolution), a **framed protocol with a header and checksum** for reliable transfer, and a faster serial link.

**Key settings**

| Setting | Value | Meaning |
|---|---|---|
| `PORT` | `"COM5"` | Serial port |
| `BAUD` | `460800` | Serial speed (must match the ESP32 firmware) |
| `FS` | `16000` | Sample rate (Hz) |
| `RECORD_TIME` | `6` | Total recording length |
| `NOISE_TIME` | `2` | Initial silence used for the noise profile |
| `FFT_SIZE` | `1024` | Frame length (64 ms) |
| `HOP_SIZE` | `256` | Step between frames (75 % overlap) |

**Step by step**

1. **Record** 6 s as float32. First 2 s: stay quiet; next 4 s: speak.
2. **Pre-process:** remove DC offset, normalise to 0.85 peak, convert to int16.
3. **Noise estimation:** sends the `N` command (as a framed packet), then each noise frame (122 frames) as a checksummed audio packet; each one must be answered with an `A` (ACK). The ESP32 finally replies `R` (ready). Any `E` reply aborts with an error.
4. **Processing:** the signal is zero-padded to a whole number of frames (372 frames for 6 s), then `P` + frame count is sent. For each frame, the script sends an audio packet, receives a processed audio packet (header, length, payload, checksum – the checksum is verified), and then receives an ACK. At the end the ESP32 sends `F` (finished).
5. **Reconstruct:** each returned frame is multiplied by a Hann window and added into the output buffer; the sum of squared windows is tracked and divided out (weighted overlap-add). The padding is removed, DC is removed, and the signal is normalised to 0.85 peak.
6. **Save** as `ESP32_HighQuality_Clean_Voice.wav` (this name is fixed – it **overwrites** the previous result).
7. **Report levels:** prints input, noise-floor and output levels in dB (RMS), then plays the cleaned audio.

**Helper functions**

| Function | Purpose |
|---|---|
| `send_command(command)` | Sends `A5 5A` + one command byte |
| `send_audio_packet(frame)` | Sends header + length + int16 payload + XOR checksum |
| `receive_response()` | Scans the serial stream for the `5A A5` response header and returns the one-byte status that follows it |

---

## Test / diagnostic scripts

These are small scripts used to bring the system up step by step. All ESP32 tests use `COM5` – edit `PORT` first.

| Script | What it tests | Settings | Success condition |
|---|---|---|---|
| `audio_test.py` | Laptop microphone and speakers only. Records 5 s at 16 kHz mono and plays it back. No ESP32 needed. | 16 kHz, 5 s, float32 | You hear your recording |
| `serial_test.py` | Serial handshake. Opens the port, waits 4 s (opening the port can reset the ESP32), clears old boot messages, sends `H`. | 115200 baud | Reply contains `HELLO_FROM_ESP32` → prints `SUCCESS!` |
| `p32_test.py` | Same idea as `serial_test.py` but simpler: sends `H` and prints the first line the ESP32 returns. | 115200 baud | Any sensible reply line is printed |
| `test_esp32.py` | Audio-frame transfer. Sends `N` followed by one frame of 512 zero samples (1024 bytes). | **921600 baud** | ESP32 replies `A` → prints `SUCCESS!` |
| `mic_esp32_test.py` | End-to-end microphone → Python → ESP32 for one frame. Records 512 samples, normalises to 0.8 peak, converts to int16, sends `A` + the 1024 bytes. | 115200 baud | ESP32 replies `K` → prints `SUCCESS!` |

> **Note:** these tests use different baud rates and slightly different command bytes, because they were written at different stages of development. They only pass against firmware that matches the particular script. The two main programs use `115200` (`fast_esp32_audio.py`) and `460800` (`esp32_noise_reduction.py`).

---

## Audio (WAV) files

All files are **16 kHz, mono, 16-bit PCM**.

| File | Length | Source |
|---|---|---|
| `Original_Audio.wav`, `Original_Audio_1.wav`, `Original_Audio_2.wav` | 4 s | Raw microphone recordings from three runs of `fast_esp32_audio.py` |
| `Clean_Audio.wav`, `Clean_Audio_1.wav`, `Clean_Audio_2.wav` | 4 s | Processed + volume-boosted result for the matching `Original_Audio*` run |
| `ESP32_HighQuality_Clean_Voice.wav` | 6 s | Output of `esp32_noise_reduction.py` |
| `Original_Voice.wav` | 4 s | Earlier raw test recording (no script in this repo creates this name) |
| `ESP32_Clean_Voice.wav` | 4 s | Earlier processed result (no script in this repo creates this name) |

Compare each `Original_*` file with its `Clean_*` partner to hear the effect of the processing.

---

## Serial protocols

The firmware must speak the same protocol as the script you run.

### A. `fast_esp32_audio.py` – 115200 baud, raw bytes

| Direction | Bytes | Meaning |
|---|---|---|
| PC → ESP32 | `N` + `uint32` (LE) | Start noise estimation, number of noise frames |
| ESP32 → PC | `R` | Command accepted |
| PC → ESP32 | 1024 bytes (512 × int16 LE) | One noise frame |
| ESP32 → PC | `A` | Frame received (repeat for each noise frame) |
| ESP32 → PC | `R` | Noise profile complete |
| PC → ESP32 | `P` + `uint32` (LE) | Start processing, number of frames |
| ESP32 → PC | `R` | Ready |
| PC → ESP32 | 1024 bytes | Frame to process |
| ESP32 → PC | 1024 bytes | Processed frame |
| PC → ESP32 | `A` | Processed frame received (repeat per frame) |
| ESP32 → PC | `D` | Done |

### B. `esp32_noise_reduction.py` – 460800 baud, framed packets

Header bytes: PC → ESP32 = `A5 5A`, ESP32 → PC status = `5A A5`.

**Command packet (PC → ESP32):** `A5 5A` + command byte (`N` or `P`)

**Audio packet (both directions):**

```
A5 5A | length (uint16 LE) | payload (int16 LE samples) | checksum (XOR of payload bytes)
```

Payload is 2048 bytes (1024 samples).

**Status reply (ESP32 → PC):** `5A A5` + one byte:

| Byte | Meaning |
|---|---|
| `A` | ACK – packet accepted |
| `R` | Ready – noise estimation finished |
| `F` | Finished – all frames processed |
| `E` | Error |

After `P`, the PC sends the frame count as a raw `uint32` (LE). Then per frame: audio packet out → audio packet back (checksum verified) → status `A`.

### C. Test scripts

| Script | PC sends | Expected reply |
|---|---|---|
| `serial_test.py` / `p32_test.py` | `H` | `HELLO_FROM_ESP32` |
| `test_esp32.py` | `N` + 1024 zero bytes | `A` |
| `mic_esp32_test.py` | `A` + 1024 bytes | `K` |

---

## Configuration reference

Values that must be consistent between the PC scripts and the ESP32 firmware:

- **Baud rate** (`BAUD`)
- **Sample rate** (`FS = 16000`)
- **Frame size** (`FFT_SIZE`) – the ESP32 expects exactly this many samples per frame
- **Hop size** (`HOP_SIZE`)
- **Byte order and format** – int16, little-endian
- **Command bytes and packet layout** (see above)

If you change the frame size or the number of frames, update the firmware to match.

---

## Signal-processing details

- **Framing.** The signal is cut into windows of `FFT_SIZE` samples every `HOP_SIZE` samples (50 % overlap in `fast_esp32_audio.py`, 75 % in `esp32_noise_reduction.py`).
- **Noise profile.** The initial silent part of the recording is used by the ESP32 as the reference for background noise.
- **Overlap-add.** Processed frames are summed back at their original positions and divided by the accumulated window weight so that the level stays uniform across frame boundaries. The two scripts do this slightly differently: `fast_esp32_audio.py` adds the returned frames as-is and divides by the sum of the Hann window; `esp32_noise_reduction.py` multiplies each returned frame by the Hann window and divides by the sum of the squared window.
- **DC removal.** The mean is subtracted from the input (v2) and from the output (both) to remove any constant offset.
- **Level control.**
  - v1: normalise to 95 % of full scale, multiply by `VOICE_BOOST` (1.8), re-limit the peak, clip to int16.
  - v2: normalise input and output to 0.85 of full scale.
- **Reporting (v2).** Input, noise-floor and output levels are printed in dB: `20·log10(RMS)`.

---

## Troubleshooting

| Symptom | Likely cause / fix |
|---|---|
| `could not open port 'COM5'` | Wrong port name, or another program (Arduino Serial Monitor, PuTTY) has the port open. Close it and fix `PORT`. |
| Reply is empty / timeout | Baud rate mismatch with the firmware, wrong firmware flashed, or ESP32 still booting – opening the port resets many ESP32 boards (that is why the scripts sleep 2–4 s). |
| `NO CORRECT RESPONSE` in `serial_test.py` | Firmware does not answer `H` with `HELLO_FROM_ESP32`. |
| `Audio packet checksum failed` | Serial noise or a baud-rate mismatch; try a shorter/better USB cable or lower the baud rate in both firmware and script. |
| `Invalid processed audio packet size` | The firmware is returning a different frame size than `FFT_SIZE × 2` bytes. |
| `ESP32 stopped responding at frame N` | Firmware crash, watchdog reset, or processing too slow for the timeout. |
| No sound / wrong device | Check your OS default input/output device, or list devices with `python -m sounddevice`. |
| Output too quiet or too loud | Adjust `VOICE_BOOST` / `TARGET_PEAK` in `fast_esp32_audio.py`. |

---

## Known limitations and next steps

- **ESP32 firmware is not in this repository.** The Python programs and the protocols above define what the firmware must do, but the sketch/firmware itself (and therefore the exact noise-reduction algorithm running on the ESP32) is not included. Adding it (for example in a `firmware/` folder) would make the project reproducible.
- **Offline, not real-time.** The scripts record first and process afterwards. They do not produce live anti-noise or live pass-through audio, so this is a noise-reduction / speech-enhancement pipeline rather than real-time active noise cancellation.
- **Hard-coded settings.** `PORT`, baud rates and durations are constants in each script; command-line arguments or a shared `config.py` would reduce duplication.
- **Duplicated protocol code.** The test scripts and the two main programs each contain their own serial code; a small shared module would help.
- **Dependencies are not pinned.** Consider adding a `requirements.txt`:

  ```
  numpy
  sounddevice
  pyserial
  scipy
  ```
- **Output naming differs.** `fast_esp32_audio.py` auto-numbers its files, while `esp32_noise_reduction.py` always overwrites `ESP32_HighQuality_Clean_Voice.wav`.
- Consider adding a `LICENSE` file and a short demonstration (waveform/spectrogram comparison) of one `Original_*` vs `Clean_*` pair.
