import os
import time
import struct
import serial
import numpy as np
import sounddevice as sd
from scipy.io.wavfile import write


# ============================================================
# ESP32 AUDIO NOISE REDUCTION + VOICE ENHANCEMENT
# ============================================================

# ---------------- SERIAL ----------------

PORT = "COM5"
BAUD = 115200


# ---------------- AUDIO ----------------

FS = 16000

RECORD_SECONDS = 4
NOISE_SECONDS = 1

FFT_SIZE = 512
HOP_SIZE = 256


# ============================================================
# VOICE ENHANCEMENT SETTINGS
# ============================================================

# Additional volume boost after ESP32 processing
VOICE_BOOST = 1.8

# Final desired peak level
TARGET_PEAK = 0.95 * 32767


# ============================================================
# PLAYBACK
# ============================================================

PLAY_ORIGINAL = True
PLAY_CLEAN = True


# ============================================================
# SIMU1 FOLDER
# ============================================================

SIMU1_FOLDER = os.path.dirname(
    os.path.abspath(__file__)
)


# ============================================================
# UNIQUE FILE NAME
# ============================================================

def get_unique_filename(base_name):

    filename = os.path.join(
        SIMU1_FOLDER,
        base_name + ".wav"
    )

    if not os.path.exists(filename):
        return filename

    number = 1

    while True:

        filename = os.path.join(
            SIMU1_FOLDER,
            f"{base_name}_{number}.wav"
        )

        if not os.path.exists(filename):
            return filename

        number += 1


# ============================================================
# FILE NAMES
# ============================================================

ORIGINAL_PATH = get_unique_filename(
    "Original_Audio"
)

CLEAN_PATH = get_unique_filename(
    "Clean_Audio"
)


# ============================================================
# HEADER
# ============================================================

print()
print("======================================================")
print("       ESP32 ACTIVE VOICE NOISE REDUCTION")
print("======================================================")
print()

print("Folder:")
print(SIMU1_FOLDER)
print()

print("Original file:")
print(os.path.basename(ORIGINAL_PATH))
print()

print("Clean file:")
print(os.path.basename(CLEAN_PATH))
print()

print("Voice boost:", VOICE_BOOST)
print()


# ============================================================
# RECORDING
# ============================================================

print("======================================================")
print("                    RECORDING")
print("======================================================")
print()

print("Duration:", RECORD_SECONDS, "seconds")
print()
print("FIRST 1 SECOND:")
print("  Keep completely QUIET.")
print("  Background noise is measured here.")
print()
print("NEXT 3 SECONDS:")
print("  Speak normally.")
print()

input(
    "Press ENTER to start recording..."
)

print()
print("Recording started...")
print()


audio = sd.rec(
    int(RECORD_SECONDS * FS),
    samplerate=FS,
    channels=1,
    dtype="int16"
)

sd.wait()

audio = audio.flatten()

print()
print("Recording finished.")
print()


# ============================================================
# SAVE ORIGINAL IMMEDIATELY
# ============================================================

try:

    write(
        ORIGINAL_PATH,
        FS,
        audio
    )

except Exception as e:

    print()
    print("ERROR SAVING ORIGINAL AUDIO")
    print("--------------------------------")
    print(e)
    raise SystemExit


# ============================================================
# VERIFY ORIGINAL
# ============================================================

print("======================================================")
print("              ORIGINAL AUDIO SAVED")
print("======================================================")
print()

print(
    ORIGINAL_PATH
)

print()

print(
    "Size:",
    os.path.getsize(ORIGINAL_PATH),
    "bytes"
)

print()


# ============================================================
# PLAY ORIGINAL
# ============================================================

if PLAY_ORIGINAL:

    print(
        "Playing original recording..."
    )

    print()

    sd.play(
        audio.astype(np.float32) / 32768.0,
        FS
    )

    sd.wait()

    print(
        "Original playback complete."
    )

    print()


# ============================================================
# CREATE FRAMES
# ============================================================

def make_frames(signal):

    frames = []

    for start in range(
        0,
        len(signal) - FFT_SIZE + 1,
        HOP_SIZE
    ):

        frame = signal[
            start:start + FFT_SIZE
        ]

        frames.append(
            frame.astype(np.int16)
        )

    return frames


frames = make_frames(
    audio
)


# ============================================================
# CREATE NOISE REFERENCE
# ============================================================

noise_samples = int(
    NOISE_SECONDS * FS
)

noise_audio = audio[
    :noise_samples
]

noise_frames = make_frames(
    noise_audio
)


total_frames = len(
    frames
)

noise_frame_count = len(
    noise_frames
)


print("======================================================")
print("                 FRAME INFORMATION")
print("======================================================")
print()

print(
    "Samples      :",
    len(audio)
)

print(
    "FFT size     :",
    FFT_SIZE
)

print(
    "Hop size     :",
    HOP_SIZE
)

print(
    "Total frames :",
    total_frames
)

print(
    "Noise frames :",
    noise_frame_count
)

print()


# ============================================================
# CONNECT ESP32
# ============================================================

print("======================================================")
print("                  ESP32 CONNECTION")
print("======================================================")
print()

print(
    "Connecting to",
    PORT,
    "..."
)

try:

    esp = serial.Serial(
        PORT,
        BAUD,
        timeout=2,
        write_timeout=15
    )

except Exception as e:

    print()
    print("ESP32 CONNECTION FAILED")
    print("--------------------------------")
    print(e)
    print()
    print("Original recording is safe:")
    print(ORIGINAL_PATH)

    raise SystemExit


time.sleep(2)

esp.reset_input_buffer()
esp.reset_output_buffer()

print(
    "ESP32 connected."
)

print()


# ============================================================
# STEP 1 - NOISE ESTIMATION
# ============================================================

print("======================================================")
print("          STEP 1/2 - NOISE ESTIMATION")
print("======================================================")
print()


print(
    "Sending N command..."
)

esp.write(b"N")

esp.write(
    struct.pack(
        "<I",
        noise_frame_count
    )
)

esp.flush()


# Wait for R
response = esp.read(1)


print(
    "ESP32 response:",
    repr(response)
)

print()


if response != b"R":

    print(
        "ERROR: ESP32 rejected noise command."
    )

    print(
        "Received:",
        repr(response)
    )

    print()
    print(
        "Original recording:"
    )
    print(
        ORIGINAL_PATH
    )

    esp.close()

    raise SystemExit


print(
    "Noise command accepted."
)

print()


# ============================================================
# SEND NOISE FRAMES
# ============================================================

for i, frame in enumerate(
    noise_frames
):

    data = frame.astype(
        "<i2"
    ).tobytes()


    esp.write(
        data
    )

    esp.flush()


    ack = esp.read(1)


    if ack != b"A":

        print()
        print()

        print(
            "ERROR during noise estimation."
        )

        print(
            "Frame:",
            i + 1
        )

        print(
            "ESP32 returned:",
            repr(ack)
        )

        esp.close()

        raise SystemExit


    print(
        f"\rNoise frame "
        f"{i + 1}/{noise_frame_count}",
        end=""
    )


print()
print()


# ============================================================
# NOISE PROFILE COMPLETE
# ============================================================

response = esp.read(1)


if response != b"R":

    print(
        "ERROR: ESP32 noise profile failed."
    )

    print(
        "Received:",
        repr(response)
    )

    esp.close()

    raise SystemExit


print(
    "Noise profile completed."
)

print()


# ============================================================
# STEP 2 - ESP32 PROCESSING
# ============================================================

print("======================================================")
print("          STEP 2/2 - ESP32 PROCESSING")
print("======================================================")
print()


print(
    "Sending P command..."
)

esp.write(b"P")

esp.write(
    struct.pack(
        "<I",
        total_frames
    )
)

esp.flush()


response = esp.read(1)


print(
    "ESP32 response:",
    repr(response)
)

print()


if response != b"R":

    print(
        "ERROR: ESP32 rejected processing command."
    )

    print(
        "Received:",
        repr(response)
    )

    esp.close()

    raise SystemExit


print(
    "ESP32 ready."
)

print()


# ============================================================
# RECEIVE PROCESSED FRAMES
# ============================================================

processed_frames = []

FRAME_BYTES = FFT_SIZE * 2


for i, frame in enumerate(
    frames
):

    # --------------------------------------------------------
    # SEND ORIGINAL FRAME TO ESP32
    # --------------------------------------------------------

    frame_bytes = frame.astype(
        "<i2"
    ).tobytes()

    esp.write(
        frame_bytes
    )

    esp.flush()


    # --------------------------------------------------------
    # RECEIVE PROCESSED FRAME
    # --------------------------------------------------------

    received = bytearray()

    start_time = time.time()


    while len(received) < FRAME_BYTES:

        chunk = esp.read(
            FRAME_BYTES - len(received)
        )

        if chunk:

            received.extend(
                chunk
            )


        if (
            time.time()
            - start_time
            > 20
        ):

            print()
            print()

            print(
                "ERROR: ESP32 processing timeout."
            )

            print()

            print(
                "Original recording:"
            )

            print(
                ORIGINAL_PATH
            )

            esp.close()

            raise SystemExit


    # --------------------------------------------------------
    # CONVERT FRAME
    # --------------------------------------------------------

    clean_frame = np.frombuffer(
        received,
        dtype="<i2"
    ).copy()


    processed_frames.append(
        clean_frame
    )


    # --------------------------------------------------------
    # ACK
    # --------------------------------------------------------

    esp.write(
        b"A"
    )

    esp.flush()


    print(
        f"\rProcessing frame "
        f"{i + 1}/{total_frames}",
        end=""
    )


print()
print()


# ============================================================
# ESP32 DONE
# ============================================================

done = esp.read(1)


print(
    "ESP32 final response:",
    repr(done)
)


if done == b"D":

    print(
        "ESP32 processing completed."
    )

else:

    print(
        "WARNING: Unexpected final response."
    )


esp.close()

print(
    "ESP32 connection closed."
)

print()


# ============================================================
# RECONSTRUCT CLEAN AUDIO
# ============================================================

print("======================================================")
print("             RECONSTRUCTING AUDIO")
print("======================================================")
print()


output_length = (
    (total_frames - 1)
    * HOP_SIZE
    + FFT_SIZE
)


clean_audio = np.zeros(
    output_length,
    dtype=np.float64
)

window_sum = np.zeros(
    output_length,
    dtype=np.float64
)


# Hann window
window = np.hanning(
    FFT_SIZE
)


# ============================================================
# OVERLAP-ADD
# ============================================================

for i, frame in enumerate(
    processed_frames
):

    start = (
        i * HOP_SIZE
    )

    end = (
        start + FFT_SIZE
    )


    clean_audio[
        start:end
    ] += frame.astype(
        np.float64
    )


    window_sum[
        start:end
    ] += window


# ============================================================
# NORMALIZE OVERLAP
# ============================================================

valid = (
    window_sum > 1e-8
)

clean_audio[valid] /= (
    window_sum[valid]
)


# ============================================================
# REMOVE DC
# ============================================================

clean_audio -= np.mean(
    clean_audio
)


# ============================================================
# AUTOMATIC VOLUME ENHANCEMENT
# ============================================================

print(
    "Enhancing processed voice volume..."
)

print()


# ------------------------------------------------------------
# MEASURE CLEAN SIGNAL
# ------------------------------------------------------------

current_peak = np.max(
    np.abs(clean_audio)
)


current_rms = np.sqrt(
    np.mean(
        clean_audio ** 2
    )
)


print(
    "Before enhancement:"
)

print(
    "Peak:",
    round(current_peak, 2)
)

print(
    "RMS :",
    round(current_rms, 2)
)

print()


# ------------------------------------------------------------
# NORMALIZE FIRST
# ------------------------------------------------------------

if current_peak > 1:

    normalization_gain = (
        TARGET_PEAK
        / current_peak
    )

    clean_audio *= (
        normalization_gain
    )


# ------------------------------------------------------------
# EXTRA VOICE BOOST
# ------------------------------------------------------------

clean_audio *= VOICE_BOOST


# ------------------------------------------------------------
# FINAL PEAK CONTROL
# ------------------------------------------------------------

peak = np.max(
    np.abs(clean_audio)
)


if peak > TARGET_PEAK:

    clean_audio *= (
        TARGET_PEAK
        / peak
    )


# ============================================================
# FINAL CLIPPING PROTECTION
# ============================================================

clean_audio = np.clip(
    clean_audio,
    -32768,
    32767
)


# ============================================================
# INT16
# ============================================================

clean_audio = clean_audio.astype(
    np.int16
)


# Same duration as original
clean_audio = clean_audio[
    :len(audio)
]


# ============================================================
# SAVE CLEAN AUDIO
# ============================================================

write(
    CLEAN_PATH,
    FS,
    clean_audio
)


# ============================================================
# VERIFY CLEAN FILE
# ============================================================

print("======================================================")
print("                CLEAN AUDIO SAVED")
print("======================================================")
print()

print(
    CLEAN_PATH
)

print()

print(
    "Size:",
    os.path.getsize(CLEAN_PATH),
    "bytes"
)

print()


# ============================================================
# FINAL VOLUME INFORMATION
# ============================================================

final_peak = np.max(
    np.abs(clean_audio)
)

final_rms = np.sqrt(
    np.mean(
        clean_audio.astype(
            np.float64
        ) ** 2
    )
)


print(
    "Final clean-audio peak:",
    round(final_peak, 2)
)

print(
    "Final clean-audio RMS :",
    round(final_rms, 2)
)

print()


# ============================================================
# PLAY CLEAN AUDIO
# ============================================================

if PLAY_CLEAN:

    print("======================================================")
    print("          PLAYING CLEAN ESP32 AUDIO")
    print("======================================================")
    print()

    sd.play(
        clean_audio.astype(
            np.float32
        ) / 32768.0,
        FS
    )

    sd.wait()

    print()

    print(
        "Clean playback complete."
    )


# ============================================================
# FINAL RESULT
# ============================================================

print()
print("======================================================")
print("                  SUCCESS")
print("======================================================")
print()

print("ORIGINAL AUDIO")
print("----------------")
print(
    ORIGINAL_PATH
)

print()

print("CLEAN / ENHANCED AUDIO")
print("-----------------------")
print(
    CLEAN_PATH
)

print()

print("Both files are inside:")
print(
    SIMU1_FOLDER
)

print()
print("Previous files were NOT overwritten.")
print()