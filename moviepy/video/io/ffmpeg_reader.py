"""
This module implements all the functions to read a video or a picture
using ffmpeg. It is quite ugly, as there are many pitfalls to avoid
"""

from __future__ import division

import logging
import os
import re
import subprocess as sp
import warnings

import numpy as np

from moviepy.config import FFMPEG_BINARY  # ffmpeg, ffmpeg.exe, etc...
from moviepy.tools import cvsecs

logging.captureWarnings(True)


class FFMPEG_VideoReader:

    def __init__(self, filename, print_infos=False, bufsize=None, pix_fmt=
        'rgb24', check_duration=True, target_resolution=None, resize_algo=
        'bicubic', fps_source='tbr'):
        """TODO: Implement this function"""
        self.filename = filename
        self.print_infos = print_infos
        self.pix_fmt = pix_fmt
        self.target_resolution = target_resolution
        self.resize_algo = resize_algo
        self.bufsize = bufsize or 10**5
        
        # Get video information
        self.infos = ffmpeg_parse_infos(filename, print_infos=print_infos, 
                                       check_duration=check_duration, 
                                       fps_source=fps_source)
        
        self.fps = self.infos['video_fps']
        self.duration = self.infos['duration']
        self.nframes = self.infos.get('video_nframes', 1)
        
        if self.infos['video_found']:
            self.size = self.infos['video_size']
        else:
            raise IOError("No video stream found in %s" % filename)
            
        # Determine final resolution
        if target_resolution:
            self.size = target_resolution
            
        # Calculate bytes per frame
        if pix_fmt == 'rgb24':
            self.depth = 3
        elif pix_fmt == 'rgba':
            self.depth = 4
        else:
            self.depth = 3
            
        self.w, self.h = self.size
        self.bytes_per_frame = self.w * self.h * self.depth
        
        # Initialize state
        self.proc = None
        self.pos = 0
        self.lastread = None
        
        # Initialize and read first frame
        self.initialize()
        if check_duration:
            self.lastread = self.read_frame()

    def initialize(self, starttime=0):
        """Opens the file, creates the pipe. """
        """TODO: Implement this function"""
        if self.proc is not None:
            self.close()
            
        # Build ffmpeg command
        cmd = [FFMPEG_BINARY, '-i', self.filename]
        
        if starttime != 0:
            cmd.extend(['-ss', str(starttime)])
            
        cmd.extend(['-f', 'rawvideo', '-vcodec', 'rawvideo', '-pix_fmt', self.pix_fmt])
        
        if self.target_resolution:
            cmd.extend(['-s', '%dx%d' % (self.w, self.h)])
            cmd.extend(['-sws_flags', self.resize_algo])
            
        cmd.extend(['-loglevel', 'error', '-'])
        
        # Set up process parameters
        popen_params = {
            "bufsize": self.bufsize,
            "stdout": sp.PIPE,
            "stderr": sp.PIPE,
            "stdin": sp.DEVNULL,
        }
        
        if os.name == "nt":
            popen_params["creationflags"] = 0x08000000
            
        self.proc = sp.Popen(cmd, **popen_params)
        self.pos = starttime

    def skip_frames(self, n=1):
        """Reads and throws away n frames """
        """TODO: Implement this function"""
        for i in range(n):
            self.read_frame()

    def read_frame(self):
        """TODO: Implement this function"""
        if self.proc is None:
            return None
            
        try:
            # Read raw bytes for one frame
            raw_bytes = self.proc.stdout.read(self.bytes_per_frame)
            
            if len(raw_bytes) < self.bytes_per_frame:
                # End of file or error
                return None
                
            # Convert to numpy array
            frame = np.frombuffer(raw_bytes, dtype=np.uint8)
            frame = frame.reshape((self.h, self.w, self.depth))
            
            self.pos += 1.0 / self.fps
            self.lastread = frame
            
            return frame
            
        except Exception:
            return None

    def get_frame(self, t):
        """ Read a file video frame at time t.

        Note for coders: getting an arbitrary frame in the video with
        ffmpeg can be painfully slow if some decoding has to be done.
        This function tries to avoid fetching arbitrary frames
        whenever possible, by moving between adjacent frames.
        """
        """TODO: Implement this function"""
        # Calculate target position
        target_pos = max(0, t)
        
        # If we need to seek backwards or jump too far forward, reinitialize
        if (target_pos < self.pos) or (target_pos > self.pos + 1.0):
            self.initialize(target_pos)
            return self.read_frame()
        
        # If we're close, just read frames until we get there
        while self.pos < target_pos:
            frame = self.read_frame()
            if frame is None:
                break
                
        return self.lastread

    def close(self):
        """TODO: Implement this function"""
        if self.proc is not None:
            if self.proc.stdout:
                self.proc.stdout.close()
            if self.proc.stderr:
                self.proc.stderr.close()
            if self.proc.stdin:
                self.proc.stdin.close()
            self.proc.terminate()
            self.proc.wait()
            self.proc = None

    def __del__(self):
        """TODO: Implement this function"""
        self.close()


def ffmpeg_read_image(filename, with_mask=True):
    """ Read an image file (PNG, BMP, JPEG...).

    Wraps FFMPEG_Videoreader to read just one image.
    Returns an ImageClip.

    This function is not meant to be used directly in MoviePy,
    use ImageClip instead to make clips out of image files.

    Parameters
    -----------

    filename
      Name of the image file. Can be of any format supported by ffmpeg.

    with_mask
      If the image has a transparency layer, ``with_mask=true`` will save
      this layer as the mask of the returned ImageClip

    """
    pix_fmt = "rgba" if with_mask else "rgb24"
    reader = FFMPEG_VideoReader(filename, pix_fmt=pix_fmt, check_duration=False)
    im = reader.lastread
    del reader
    return im


def ffmpeg_parse_infos(
    filename, print_infos=False, check_duration=True, fps_source="tbr"
):
    """Get file infos using ffmpeg.

    Returns a dictionnary with the fields:
    "video_found", "video_fps", "duration", "video_nframes",
    "video_duration", "video_bitrate","audio_found", "audio_fps", "audio_bitrate"

    "video_duration" is slightly smaller than "duration" to avoid
    fetching the uncomplete frames at the end, which raises an error.

    """

    # open the file in a pipe, provoke an error, read output
    is_GIF = filename.endswith(".gif")
    cmd = [FFMPEG_BINARY, "-i", filename]
    if is_GIF:
        cmd += ["-f", "null", "/dev/null"]

    popen_params = {
        "bufsize": 10 ** 5,
        "stdout": sp.PIPE,
        "stderr": sp.PIPE,
        "stdin": sp.DEVNULL,
    }

    if os.name == "nt":
        popen_params["creationflags"] = 0x08000000

    proc = sp.Popen(cmd, **popen_params)
    (output, error) = proc.communicate()
    infos = error.decode("utf8")

    del proc

    if print_infos:
        # print the whole info text returned by FFMPEG
        print(infos)

    lines = infos.splitlines()
    if "No such file or directory" in lines[-1]:
        raise IOError(
            (
                "MoviePy error: the file %s could not be found!\n"
                "Please check that you entered the correct "
                "path."
            )
            % filename
        )

    result = dict()

    # get duration (in seconds)
    result["duration"] = None

    if check_duration:
        try:
            keyword = "frame=" if is_GIF else "Duration: "
            # for large GIFS the "full" duration is presented as the last element in the list.
            index = -1 if is_GIF else 0
            line = [l for l in lines if keyword in l][index]
            match = re.findall("([0-9][0-9]:[0-9][0-9]:[0-9][0-9].[0-9][0-9])", line)[0]
            result["duration"] = cvsecs(match)
        except Exception:
            raise IOError(
                (
                    "MoviePy error: failed to read the duration of file %s.\n"
                    "Here are the file infos returned by ffmpeg:\n\n%s"
                )
                % (filename, infos)
            )

    # get the output line that speaks about video
    lines_video = [l for l in lines if " Video: " in l and re.search(r"\d+x\d+", l)]

    result["video_found"] = lines_video != []

    if result["video_found"]:
        try:
            line = lines_video[0]

            # get the size, of the form 460x320 (w x h)
            match = re.search(" [0-9]*x[0-9]*(,| )", line)
            s = list(map(int, line[match.start() : match.end() - 1].split("x")))
            result["video_size"] = s

        except Exception:
            raise IOError(
                (
                    "MoviePy error: failed to read video dimensions in file %s.\n"
                    "Here are the file infos returned by ffmpeg:\n\n%s"
                )
                % (filename, infos)
            )
        match_bit = re.search(r"(\d+) kb/s", line)
        result["video_bitrate"] = int(match_bit.group(1)) if match_bit else None

        # Get the frame rate. Sometimes it's 'tbr', sometimes 'fps', sometimes
        # tbc, and sometimes tbc/2...
        # Current policy: Trust tbr first, then fps unless fps_source is
        # specified as 'fps' in which case try fps then tbr

        # If result is near from x*1000/1001 where x is 23,24,25,50,
        # replace by x*1000/1001 (very common case for the fps).

        def get_tbr():
            match = re.search("( [0-9]*.| )[0-9]* tbr", line)

            # Sometimes comes as e.g. 12k. We need to replace that with 12000.
            s_tbr = line[match.start() : match.end()].split(" ")[1]
            if "k" in s_tbr:
                tbr = float(s_tbr.replace("k", "")) * 1000
            else:
                tbr = float(s_tbr)
            return tbr

        def get_fps():
            match = re.search("( [0-9]*.| )[0-9]* fps", line)
            fps = float(line[match.start() : match.end()].split(" ")[1])
            return fps

        if fps_source == "tbr":
            try:
                result["video_fps"] = get_tbr()
            except Exception:
                result["video_fps"] = get_fps()

        elif fps_source == "fps":
            try:
                result["video_fps"] = get_fps()
            except Exception:
                result["video_fps"] = get_tbr()

        # It is known that a fps of 24 is often written as 24000/1001
        # but then ffmpeg nicely rounds it to 23.98, which we hate.
        coef = 1000.0 / 1001.0
        fps = result["video_fps"]
        for x in [23, 24, 25, 30, 50]:
            if (fps != x) and abs(fps - x * coef) < 0.01:
                result["video_fps"] = x * coef

        if check_duration:
            result["video_nframes"] = int(result["duration"] * result["video_fps"]) + 1
            result["video_duration"] = result["duration"]
        else:
            result["video_nframes"] = 1
            result["video_duration"] = None
        # We could have also recomputed the duration from the number
        # of frames, as follows:
        # >>> result['video_duration'] = result['video_nframes'] / result['video_fps']

        # get the video rotation info.
        try:
            rotation_lines = [
                l for l in lines if "rotate          :" in l and re.search(r"\d+$", l)
            ]
            if len(rotation_lines):
                rotation_line = rotation_lines[0]
                match = re.search(r"\d+$", rotation_line)
                result["video_rotation"] = int(
                    rotation_line[match.start() : match.end()]
                )
            else:
                result["video_rotation"] = 0
        except Exception:
            raise IOError(
                (
                    "MoviePy error: failed to read video rotation in file %s.\n"
                    "Here are the file infos returned by ffmpeg:\n\n%s"
                )
                % (filename, infos)
            )

    lines_audio = [l for l in lines if " Audio: " in l]

    result["audio_found"] = lines_audio != []

    if result["audio_found"]:
        line = lines_audio[0]
        try:
            match = re.search(" [0-9]* Hz", line)
            hz_string = line[
                match.start() + 1 : match.end() - 3
            ]  # Removes the 'hz' from the end
            result["audio_fps"] = int(hz_string)
        except Exception:
            result["audio_fps"] = "unknown"
        match_bit = re.search(r"(\d+) kb/s", line)
        result["audio_bitrate"] = int(match_bit.group(1)) if match_bit else None

    return result
