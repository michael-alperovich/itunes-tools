# Test data

Small audio files for tests that read tags with `mutagen`. Tests copy them to a temporary folder before
adding tags, so these files stay untagged.

- `silence.mp3`, `silence.m4a`: one second of silence, 44.1 kHz stereo, 128 kbps, made with:

  ```powershell
  ffmpeg -f lavfi -i anullsrc=r=44100:cl=stereo -t 1 -map_metadata -1 -c:a libmp3lame -b:a 128k -id3v2_version 0 -write_xing 1 silence.mp3
  ffmpeg -f lavfi -i anullsrc=r=44100:cl=stereo -t 1 -map_metadata -1 -fflags +bitexact -flags:a +bitexact -c:a aac -b:a 128k silence.m4a
  ```
