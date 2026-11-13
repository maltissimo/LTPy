# Now the fun begins:
import threading
import time
import math
import os
import numpy as np
from PyQt5.QtWidgets import QFileDialog
from scipy.ndimage import center_of_mass
from scipy import integrate
import datetime
from ControlCenter import MathUtils

LENSFOCAL = 502.5  # this is the nominal focal length in mm of our lens
ZERO_X = 5280 / 2  # Have to start somewhere, this is half of camera.Width() 2640
ZERO_Y = 4600 / 2  # Have to start somewhere, this is half of camera.Height() 2300


class Measurement():
    f = LENSFOCAL
    X0 = ZERO_X
    Y0 = ZERO_Y

    def __init__(self,

                 nr_of_points=10,  # adding a default seems sane
                 length= 0.0,  # adding a default seems sane
                 nr_of_grabs=5  # adding a default seems sane
                 ):
        # Some sanity values:

        self.length = length  # this is the length (in mm ) of the measurement
        self.points = nr_of_points  # these are the number of measurement points
        self.stepsize = 0.0  # this is the stepsize ( in mm) of the measurement
        self.nrofgrabs = nr_of_grabs  # default nr of camera grabs per measurement point
        self.nr_of_measurements_for_avg = 1 # set to 1 for safety
        self.xStartPos = 650000  # default @ middle of stage travel...
        self.today = datetime.datetime.now().strftime("%H-%M_%Y%m%d")
        self.directory = os.path.expanduser("~") # selecting the default directory as users home directory

        self.slopes_rms = 0.0
        self.slopes_fwd_rms = 0.0
        self.slopes_bwd_rms = 0.0
        self.heights_rms = 0.0
        self.heights_fwd_rms = 0.0
        self.heights_bwd_rms = 0.0

    def get_save_directory(self):
        options = QFileDialog.Options()
        options |= QFileDialog.DontUseNativeDialog
        options |= QFileDialog.ShowDirsOnly

        self.directory = QFileDialog.getExistingDirectory(
            None,
            "Select Directory",
            os.path.expanduser("~"),
            options = options
        )
        #print(self.directory)

    def save_data(self, filename, text):
        if self.directory:
            filename = os.path.join(self.directory, filename)
            with open(filename, "w", encoding="utf-8") as f:
                f.write(text)
        else:
            print("No directory selected")

    def slope_calcY(self, Y, focal=LENSFOCAL):
        # this is the core of the measurement
        slope_error = 0.5 * (math.atan((2.74 * (  ZERO_Y - Y)) / (focal * 1000)))
        return (slope_error)
    def slope_calcX(self, Y, focal=LENSFOCAL):
        # this is the core of the measurement
        slope_error = 0.5 * (math.atan((2.74 * (  ZERO_X - Y)) / (focal * 1000)))
        return (slope_error)

    def pretty_printing(self, *arrays):
        """
        Printing data in a decent format for saving.
        :param array1: a 1D np array, size N
        :param array2: a 1D np array, size N
        :return: a tab formatted text, ready to be saved
        """
        if not arrays:
            return ""
        text = ""

        # Calculate the minimum length among all provided arrays to avoid IndexError
        min_len = min(len(arr) for arr in arrays)

        # Original unsafe loop commented out:
        # for i in range(len(arrays[0])):
        
        # New safe loop:
        for i in range(min_len):
            row = []
            for array in arrays:
                val = array[i]
                try:
                    # Try to format as a float with 10 decimal places
                    formatted_val = "{:.10f}".format(float(val))
                    row.append(formatted_val)
                except (ValueError, TypeError):
                    # If conversion fails, fallback to string representation
                    row.append(str(val))
            text += "\t".join(row) + "\n"
        return (text)

    def height_calc(self, arrayY, arrayX):
        """
                Calculates the figure error given and array of positions/slopes. Given the nature of the method,
                it needs a full array, the method must be called over a fully-formed slopes array.
                see:
                http://docs.scipy.org/doc/scipy-0.14.0/reference/generated/scipy.integrate.cumtrapz.html
                :param arrayY: slopes, value to be integrated
                :param arrayX: Coordinate to integrate along, optional.
                :return: an array, heights.
                """

        heights = np.array([])
        heights = integrate.cumtrapz(arrayY, arrayX, initial=0)
        return (heights)


    def FOP_smoothing(self, arrayX):
        """"
        This function is designed to smooth out the Fuck Off Points (FOP) in the measurement.
        Those points are the ones sticking out of the curve by more than 4 times the RMS.
        The function calculates the average of the 2 point either side of the FOP, and replaces the FOP with the average.

        :param arrayX: an array of slopes.
        :return: an array of smoothed slopes
        """
        smoothed_array = arrayX.copy()  # or list(arrayX) if passing raw Python lists
        rms = MathUtils.RMS(arrayX)
        topvalue = 8 * rms
        n = len(arrayX)

        for i in range(1, n - 1):
            if arrayX[i] >= topvalue:
                smoothed_array[i] = (arrayX[i - 1] + arrayX[i + 1]) / 2.0

        return smoothed_array


    def figure_error(self, arrayX, arrayY):
        """
        Calculates the figure error given and array of positions/slopes
        :param arrayX: y-position of the centroid? or X-position of the head?
        :param arrayY: slopes
        :return: an array, heights.
        """
        heights = np.array([])
        heights = np.cumtrapz(arrayX, arrayY, initial=0)
        return (heights)
    def _measurement_diagnostics(self,
                                 pos_forward,
                                 pos_backward,
                                 slopes_forward,
                                 slopes_backward_rev,
                                 ):

        pos_diff = pos_forward - pos_backward[::-1]
        print("Max positional discrepancy between FWD and BWD:", np.max(np.abs(pos_diff)))

        fit_fwd, rad_fwd = MathUtils.my_fit(pos_forward, slopes_forward, order=1)
        err_fwd = slopes_forward - fit_fwd

        fit_bwd, rad_bwd = MathUtils.my_fit(pos_backward[::-1], slopes_backward_rev, order=1)
        err_bwd = slopes_backward_rev - fit_bwd

        rms_fwd = 1e6 * MathUtils.RMS(self.measurement.FOP_smoothing(err_fwd))
        rms_bwd = 1e6 * MathUtils.RMS(self.measurement.FOP_smoothing(err_bwd))

        err_avg = 0.5 * (err_fwd + err_bwd)
        rms_avg_detrended = 1e6 * MathUtils.RMS(self.measurement.FOP_smoothing(err_avg))

        print(f"\n--- DIAGNOSTICS ---")
        print(f"FWD Detrended RMS:     {rms_fwd:.3f} \u00B5rad (R = {rad_fwd / 1e6:.3f} m)")
        print(f"BWD Detrended RMS:     {rms_bwd:.3f} \u00B5rad (R = {rad_bwd / 1e6:.3f} m)")
        print(f"Avg of Detrended RMS:  {rms_avg_detrended:.3f} \u00B5rad")
        print(f"Max coordinate offset: {np.max(np.abs(pos_forward - pos_backward[::-1])):.2f} \u00B5m")
        print(f"-------------------\n")
        # =====================================================================
        return


class StabilityMeasurement():
    def __init__(self,  lock = None, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._stop_event = threading.Event()
        self._thread = None
        self._lock = lock if lock is not None else threading.RLock()
        self.data = []

    @property
    def is_running(self):
        return self._thread is not None and self._thread.is_alive()

    def stability_measurement(self, interval_sec, duration_sec,
                              on_tick, on_finished=None, on_error=None):
        """
        on_tick(timestamp): called every interval_sec from the worker thread
        on_finished(): called once when the loop ends (stopped or duration reached)
        on_error(exc): called if on_tick raises
        """
        if self._thread is not None and self._thread.is_alive():
            raise RuntimeError("Stability measurement already running!")
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._run_loop,
            args=(interval_sec, duration_sec, on_tick, on_finished, on_error),
            daemon=True,
        )
        self._thread.start()

    def _run_loop(self, interval_sec, duration_sec, on_tick, on_finished, on_error):

        start_time = time.monotonic()
        next_call = start_time
        try:
            while not self._stop_event.is_set():
                now = time.monotonic()
                if now - start_time >= duration_sec:
                    break
                with self._lock:
                    point = on_tick(timestamp = now - start_time)
                if point is not None:
                    self.data.append(point)
                next_call += interval_sec
                sleep_time = max(0.0, next_call - time.monotonic())
                if self._stop_event.wait(timeout=sleep_time):
                    break
        except Exception as exc:
            if on_error is not None:
                on_error(exc)
            else:
                raise
        finally:
            self._stop_event.set()
            if on_finished is not None:
                on_finished(list(self.data))

    def request_stop(self):
        self._stop_event.set()

    def stop(self):
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout = 5.0)


class Mirror():
    def __init__(self):
        self.mirrorlength = 400 # this is in mm
        self.mirrorwidth = 40 # this is in mm.

    def define_length(self,actual_length):
        self.mirrorlength = actual_length

    def define_width (self,actual_width):
        self.mirrorwidth = actual_width
