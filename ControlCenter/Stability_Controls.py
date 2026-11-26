import datetime
import unicodedata
import threading
from ControlCenter.Control_Utilities import *
from ControlCenter.Laser import *
from ControlCenter.Measurement import StabilityMeasurement
from ControlCenter.MotorControls import MotorControls
from Graphics.Base_Classes_graphics.Stability_GUI import *
from ControlCenter.CameraViewer_MT3 import *
from MathUtils import RMS
from Hardware.Detector import Camera
from Graphics.Base_Classes_graphics.RT_Dataplot import *
from PyQt5.QtCore import pyqtSignal

LENSFOCAL = 502.5  # this is the nominal focal length in mm of our lens
ZERO_X = 5280 / 2  # Have to start somewhere, this is half of camera.Width()
ZERO_Y = 4600 / 2  # Have to start somewhere, this is half of camera.Height()
MICRON = "\u00b5m"
STOP_WARNING = {"type": "Warning",
                "title" : "Measurement stopped!",
                "message" : "Measurement stopped by user!"}

class StabControls(QMainWindow):
    point_ready = pyqtSignal(dict)  # replaces update_signal
    finished = pyqtSignal(object)  # replaces end_signal, carries the data
    error = pyqtSignal(str)  # replaces error_signal

    f = LENSFOCAL  # this is now in mm
    X0 = ZERO_X
    Y0 = ZERO_Y

    def __init__(self, shell, motors = None , detector = None):
        # Create an instance of the Measurement_GUI class:
        super().__init__()
        self.gui = Ui_Stability_measurements()
        print("GUI inited")
        self.gui.setupUi(self)

        #The motors object have to be passed by the caller, otherwise this won't work.
        #print("Starting StabControls init... ")
        if shell is not None:
            self.shell = shell
        else:
          self.shell = Utilities.connect2Pmac()
        #print("Shell inited.")
    # Initing objects for the measurements:
        #print("Initing motors")
        if motors is not None:
            self.motors = motors
        else:
            self.motors = MotorControls(shell = self.shell)
        if detector is not None:
            self.detector = detector
        else:
            self.detector = Camera()

        self.laser = Laser()
        self.instrument_lock = threading.RLock()
        self.Stab_measurement = StabilityMeasurement(lock = self.instrument_lock)
        # Dealing with the GUI:
        self.initCameraTab()
        #print("Camera tab inited")
        self.initStab_meas()
        #print("Stability Measurement tab inited")
        # Some sanity values:

        self.time_points = None  # number of time points for the stability measurement
        self.minutes_duration = None  # duration of stability measurement, in minutes
        self.time_steps = None  # this is the stepsize in time (s) for the stability measurement
        self.nrofgrabs = 5  # default nr of camera grabs per measurement point
        self.today = datetime.datetime.now().strftime("%H-%M_%Y%m%d")
        self.starting_time = None
        self.results = ""
        self.directory = None

        self.point_ready.connect(self.on_update)
        self.finished.connect(self.endmeasurement)
        self.error.connect(self.on_thread_error)

        self.gui.time_points_input.returnPressed.connect(self.get_time_points)
        self.gui.minutes_duration_input.returnPressed.connect(self.get_minutes_duration)
        self.gui.time_steps_input.returnPressed.connect(self.get_time_steps)
        self.gui.nrofgrabs_input.returnPressed.connect(self.get_nrofgrabs)

        self.gui.startButton_2.clicked.connect(self.on_start_pressed)
        self.gui.stopButton_2.clicked.connect(self.on_stop_pressed)

        self.gui.stopButton_2.setEnabled(False)

        # Some settings:
        self.gui.nrofgrabs_display.setText(str(self.nrofgrabs))
        self.gui.time_points_display.setText(str("Not set!"))
        self.gui.time_steps_display.setText(str("Not set!"))
        self.gui.min_duration_display.setText(str("Not set!"))
        print("Main Stability measurement GUI logics Connected")

    def get_time_points(self):
        self.time_points = int(self.gui.time_points_input.text())
        self.gui.time_points_input.clear()
        self.gui.time_points_display.setText(str(self.time_points))
        self.Stab_measurement.time_points = self.time_points

    def get_minutes_duration(self):
        self.minutes_duration = int(self.gui.minutes_duration_input.text())
        self.gui.minutes_duration_input.clear()
        self.gui.min_duration_display.setText(str(self.minutes_duration))
        self.Stab_measurement.minutes_duration = self.minutes_duration

    def get_time_steps(self):
        self.time_steps = int(self.gui.time_steps_input.text())
        self.gui.time_points_input.clear()
        self.gui.time_steps_display.setText(str(self.time_steps))
        self.Stab_measurement.time_steps = self.time_steps

    def get_nrofgrabs(self):
        self.nrofgrabs = int(self.gui.nrofgrabs_input.text())
        self.gui.nrofgrabs_input.clear()
        grabs_message =str(self.nrofgrabs)
        self.gui.nrofgrabs_display.setText(grabs_message)
        self.Stab_measurement.nrofgrabs = self.nrofgrabs

    def conditions_check(self):
        if self.laser.is_on != 'ON':
            self.show_warning("Laser Warning!", "Laser is currently off, turning it on")
            self.laser.turnON(LASON)
            self.laser.is_on = self.laser.serialmessage(isLASON)
        ts, tp, md = self.time_steps, self.time_points, self.minutes_duration
        if tp is not None and md is not None:
            self.time_steps = 60 * md / tp
        elif ts is not None and tp is not None:
            self.minutes_duration = tp * ts / 60
        elif ts is not None and md is not None:
            self.time_points = int(60 * md / ts)
        else:
            self.show_warning("Missing Values!", "At least two of time steps, time points, duration are required")
            return False
        self.gui.time_steps_display.setText(str(self.time_steps))
        self.gui.time_points_display.setText(str(self.time_points))
        self.gui.min_duration_display.setText(str(self.minutes_duration))
        return True

        return True

    def print_attributes(self):
        print(f"Stability Measurement starting at {self.starting_time: %I:%M:%S)}")
        print("Nr of measurement points: ", self.time_points) #
        print(f"Measurement length:  {self.minutes_duration} minutes")
        print(f"Measurement time steps:  {self.time_steps} seconds")

    def get_all_motor_pos(self):
        """
        This spits out a formatted text. I think it's better creating a method rather than using inside the measure for cycle.
        :return: all_motor_pos.
        """
        return (MotorControls.get_all_pos())

    def writeheader(self):
        if datetime.datetime.now().strftime("%H-%M_%Y%m%d") != self.today:
            self.today = datetime.datetime.now().strftime("%H-%M_%Y%m%d")

        header = ""
        header += f"# Date of measurement: {self.today}  \n"
        header += f"# Nr of camera grabs per point: {str(self.nrofgrabs)} \n"
        header += f"# Camera exposure time per point: {str(self.camViewer.camera.camera.ExposureTime()) } [\u00B5sec]\n"
        header += f"# Total measurement duration: {str(self.minutes_duration)}\n"
        header += f"# Nr of measurement points + 1: {str(self.time_points)}\n"
        header += f"# Time interval used: {self.time_steps} second(s) \n"
        header += f"# Laser intensity preset: {str(float(self.laser.pow_level) * 1000)} [mW]\n\n\n"
        cols = ["# timestamp [s]", f"X carriage position [{MICRON}]", f"Y carriage position [{MICRON}]",
                f"Centroid X [{MICRON}]", f"Centroid Y [{MICRON}]"]
        header += "\t".join(cols) + "#\n"
        return header

    def pos_update(self):
        self.motors.messenger.pause()
        response = self.motors.messenger.get_and_update_coords()
        self.motors.messenger.update_coordinates(response)
        pos_update = self.motors.messenger.coordinates.copy()
        self.motors.messenger.resume()
        return(pos_update)

    def getXYposfromfull(self):
        full_pos = self.pos_update()
        #print(full_pos)
        return( full_pos["X"], full_pos["Y"])

    def clear_console(self):
        print("\033[H\033[J", end="")
        print("Console cleared, new measurement starting.")

    def generate_data_string(self):
        """
        Commented out due to recurring indexing error at the end of the  measurement loop: 
        MA 20260827
        
        # Safety check for array lengths to avoid index errors
        limit = min(len(self.myposarray), len(self.y_pos_list), len(self.centroid_x_list), len(self.centroid_y_list), len(self.slopesarray))
        
        """
        data_str = ""
        n_points = len(self.myposarray)
        if n_points == 0:
            return data_str

        has_bwd = getattr(self, "has_bwd_data", False)
        x_start = self.xStartPos if self.xStartPos is not None else 0.0

        for i in range(n_points):
            # X Coordinates
            x_fwd = self.pos_fwd[i] + x_start
            x_bwd = (self.pos_bwd_rev[i] + x_start) if has_bwd else x_fwd
            x_avg = self.myposarray[i] + x_start

            # Y Positions
            y_fwd = self.y_fwd[i]
            y_bwd = self.y_bwd_rev[i] if has_bwd else y_fwd
            y_avg = self.y_pos_list[i]

            # Centroids
            cx_fwd = self.cx_fwd[i]
            cx_bwd = self.cx_bwd_rev[i] if has_bwd else cx_fwd
            cx_avg = self.centroid_x_list[i]

            cy_fwd = self.cy_fwd[i]
            cy_bwd = self.cy_bwd_rev[i] if has_bwd else cy_fwd
            cy_avg = self.centroid_y_list[i]

            # Raw Slopes
            s_raw_fwd = self.slopes_fwd[i]
            s_raw_bwd = self.slopes_bwd_rev[i] if has_bwd else s_raw_fwd
            s_raw_avg = self.slopesarray[i]

            # Slope Errors (residuals)
            s_err_fwd = self.slope_err_fwd[i] if i < len(self.slope_err_fwd) else 0.0
            s_err_bwd = (self.slope_err_bwd[i] if i < len(self.slope_err_bwd) else 0.0) if has_bwd else s_err_fwd
            s_err_avg = self.slopes_to_be_plotted[i] if i < len(self.slopes_to_be_plotted) else 0.0

            # Heights
            h_fwd = self.heights_fwd[i] if i < len(self.heights_fwd) else 0.0
            h_bwd = (self.heights_bwd[i] if i < len(self.heights_bwd) else 0.0) if has_bwd else h_fwd
            h_avg = self.heightsarray[i] if i < len(self.heightsarray) else 0.0

            if has_bwd:
                row = [
                    f"{x_fwd:.4f}", f"{x_bwd:.4f}", f"{x_avg:.4f}",
                    f"{y_fwd:.4f}", f"{y_bwd:.4f}", f"{y_avg:.4f}",
                    f"{cx_fwd:.4f}", f"{cx_bwd:.4f}", f"{cx_avg:.4f}",
                    f"{cy_fwd:.4f}", f"{cy_bwd:.4f}", f"{cy_avg:.4f}",
                    f"{s_raw_fwd:.9e}", f"{s_raw_bwd:.9e}", f"{s_raw_avg:.9e}",
                    f"{s_err_fwd:.9e}", f"{s_err_bwd:.9e}", f"{s_err_avg:.9e}",
                    f"{h_fwd:.6e}", f"{h_bwd:.6e}", f"{h_avg:.6e}"
                ]
                data_str += "\t".join(row) + "\n"
            elif not has_bwd:
                row = [
                    f"{x_fwd:.4f}",
                    f"{y_fwd:.4f}",
                    f"{cx_fwd:.4f}",
                    f"{cy_fwd:.4f}",
                    f"{s_raw_fwd:.9e}",
                    f"{s_err_fwd:.9e}",
                    f"{h_fwd:.6e}"
                ]
            data_str += "\t".join(row) + "\n"

        return data_str

    def _get_starting_points(self):
        xStart, yStart = self.getXYposfromfull()
        image = self.camViewer.camera.acquire_averaged(num_frames=self.nrofgrabs)
        cx, cy = MathUtils.compute_ltp_centroid(image) # this is in pixels
        starting_values = [0.0, xStart, yStart, 2.74 * cx, 2.74 *cy]
        return(starting_values)


    def _acquire_point(self, timestamp):
        #t0 = time.perf_counter()
        start_values = self._get_starting_points()
        xPos, yPos = self.getXYposfromfull()
        #t1 = time.perf_counter()
        #print(f"Stage positions: {xPos}, {yPos}")
        image = self.camViewer.camera.acquire_averaged(num_frames=self.nrofgrabs)
        #t2 = time.perf_counter()
        if image is None:
            return None
        cx, cy = MathUtils.compute_ltp_centroid(image) # this is in pixels
        #t3 = time.perf_counter()
        row = [round(timestamp, 2), xPos, yPos, 2.74 * cx, 2.74 * cy]
        diff = [a - b for a, b in zip (row, start_values)]

        #print(f"data as acquired: {row}")
        print(f"Relative data: {diff}:.2f")
        #t4 = time.perf_counter()
        """print(
            f"stage {t1 - t0:.3f}  camera {t2 - t1:.3f}  centroid {t3 - t2:.3f} "
            f"printing {t4 - t3:.3f} total {time.perf_counter() - t0:.3f}")"""
        self.results += "\t\t".join(f"{value:.4f}" for value in diff) + "\n"
        self.point_ready.emit({"type": "camimage", "image": image.copy()})
        self.point_ready.emit({"type": "meas_plots_update", "data": diff})
        return diff

    def startMeasurement(self):
        self.point_ready.emit({"type": "print_attributes"})
        self.results = self.writeheader()
        self.Stab_measurement.stability_measurement(
            interval_sec=self.time_steps,
            duration_sec=60 * self.minutes_duration,
            on_tick=self._acquire_point,
            on_finished=self.finished.emit,
            on_error=lambda exc: self.error.emit(str(exc)),
                                                            )
    def save_data(self):

        filename = f"Stability_data_{self.today}.txt"
        save_data(self.directory, filename, self.results)
        print(f"Stability data saved into {filename}")

    def on_start_pressed(self):
        if self.Stab_measurement.is_running:
            self.show_warning(title="Measurement Thread error",
                              message="Looks like a measurement thread is running??")
            return
        if not self.conditions_check():
            return

        self.starting_time = datetime.datetime.now()
        #Moving all the GUI-related pre-measurement ops here, in order to avoid clashes between GUI updates and worker threads
        self.gui.startButton_2.setEnabled(False)
        self.gui.stopButton_2.setEnabled(True)
        self.minutes_duration = (self.time_steps * self.time_points)/60
        self.gui.min_duration_display.setText(str(self.minutes_duration))
        self.camViewer.stop_while_measuring()
        self.camViewer.camera.camera.StopGrabbing() # Commented out on 20250729 for testing self.camViewer.camera.grabdata() in startMeasurement method
        for plot in self.plot_list:
            plot.clearPlot()
        self.directory = get_save_directory()  # This updates the self.directory attribute
        self.camViewer.camera.set_grab_nr(1)
        #self.gui.nrofgrabs_display.setText("1")
        self.camViewer.camera.set_exp_time(self.camViewer.camera.camera.ExposureTime())
        try:
            self.startMeasurement()
        except Exception as exc:
            self.on_thread_error(str(exc))
            self.clear_gui()

    def on_thread_error(self, error_msg):
        print(f"Measurement Thread Error: {error_msg}")
        self.show_warning("Measurement Error", f"An error occurred during measurement:\n{error_msg}")

    def on_stop_pressed(self):
        self.gui.stopButton_2.setEnabled(False)
        self.Stab_measurement.request_stop()

    def on_update(self, data):

        #print(f"on_update received: {data} ({type(data)})")

        if not isinstance(data, dict) or "type" not in data:
            return

        msg_type = data["type"]
        #print(f"Parsed msg_type: {msg_type}")

        if msg_type == "print_attributes":
            self.print_attributes()

        if msg_type == "Warning":
            warning = myWarningBox(title = data["title"],
                                        message = data["message"])
            warning.show_warning()

        if msg_type == "camimage":
            self.camViewer.display_image(data["image"])
            self.camViewer.display_fwhm(data["image"])
            self.camViewer.display_centroid(data["image"])
            if self.camViewer.gui.Intensity_checkBox.isChecked():
                self.camViewer.display_intensity(data["image"])

        if msg_type == "final_plot_update":
            t, x, y, cx, cy = data["data"]
            cxRMS = f"{RMS(cx):.2f} [{MICRON}]"
            cyRMS = f"{RMS(cy):.2f} [{MICRON}]"
            xRMS = f"{RMS(x):.2f} [{MICRON}]"
            yRMS = f"{RMS(y):.2f} [{MICRON}]"
            for name, v, rms in zip(self.stab_names, (x, y, cx, cy), (xRMS, yRMS, cxRMS, cyRMS)):
                self.stab_plotters[name].updatePlot(self.series[name], t, v)
                self.stab_plotters[name].setCustomLabel(rms)

        if msg_type == "meas_plots_update":
            t, x, y, cx, cy = data["data"]
            for name, v in zip(self.stab_names, (x, y, cx, cy)):
                self.stab_plotters[name].updatePlot(self.series[name], t, v)

        if msg_type == "get_save_dir":
            self.measurement.get_save_directory()

        if msg_type == "end_measurement" :
            self.endmeasurement()

        if msg_type == "centroid_calc":
            self.centroid_calculation(data["image"])

        elif msg_type == "stop_measurement":
            self.on_measurement_stopped()

    def endmeasurement(self, data = None):
        self.Stab_measurement.stop()
        try:
            self.save_data()
        except Exception as exc:
            self.on_thread_error(f"Could not save data: {exc}")
        finally:
            self.clear_gui()

    def centroid_calculation(self, image):
        #print("inside centroid calculation", type(image))
        centroid = MathUtils.centroid(image)
        """self.averageX += centroid[1]  # this is the HOR vector @ Y = centroid[1], i.e. parallel to HOR axis
        self.averageY += centroid[0]  # this is the VERTICAL vector @ X = centroid[0], i.e. parallel to vertical axis"""
        #SWAPPED 20260202 due to camera rotation:
        self.averageX += centroid[0]
        self.averageY += centroid[1]

    def clear_gui(self):
    #re-set camera:
        self.camViewer.camera.set_grab_nr(5)
        self.camViewer.camera.reset_sensor()
        self.gui.nrofgrabs_display.setText("5")
        self.camViewer.start_grab()
        # Clear input fields
        self.gui.time_steps_input.clear()
        self.gui.minutes_duration_input.clear()
        self.gui.time_points_input.clear()
        self.gui.nrofgrabs_input.clear()
        self.minutes_duration = None
        self.gui.startButton_2.setEnabled(True)
        self.gui.stopButton_2.setEnabled(False)

    def on_measurement_stopped(self):

        if not self.Stab_measurement.is_running:
            try:
                self.point_ready.disconnect()
                self.finished.disconnect()
            except TypeError:
                # Already disconnected
                pass
            self.Stab_measurement.stop()
        # print("Thread killed")
        self.show_warning("Warning!", "Measurement interrupted")
        self.clear_gui()

    def center_laser(self):
        """
        First sketch of the method: 20251111.

        This function centers the laser on the CCD, while positioned at the center of the mirror.
        The idea is to run this AFTER the user has set all the relevant measurement parameters.
        Desired centroid position on Camera if laser is @ mirror center:

        X = 2640
        Y = 2300
        remember:
        Roll controls centroid X, positive roll means DECREASING centroid X value
        Pitch controls centroid Y, positive pitch means INCREASING centroid Y value

        """
        desired_centroid = [ 2640.0, 2300] # in X and Y respectively!
        tol = 0.3 # tolerance for the comparison.
        print("Centering the laser on the mirror")
        print("Some preliminary settings first...")
        print("")
        original_laser_power = self.laser.serialmessage(isOUTPOWLEVEL)
        self.laser.serialmessage(LASPOWLEVEL + "0.002")
        original_speed = self.motors.X.getjogspeed()
        self.motors.X.setjogspeed(20)
        self.motors.xmove.move_rel(distance = self.length/2)
        self.waitformoveend()

        mov_unit = 0.0002 # based on the observation that 0.0002 deg movements means about 1 pixel variation.
        print("Starting the centering loop now...")
        while n <= 10: #let's do 10 iterations max.
            print(f"iteration nr {n}")
            print("")
            image = self.camViewer.camera.grabdata()
            if image is not None:
                meas_centroid = MathUtils.centroid(image)
                # centroid[1] this is the HOR vector @ Y = centroid[1], i.e. parallel to HOR axis
                # centroid [0] this is the VERTICAL vector @ X = centroid[0], i.e. parallel to vertical axi
            centroid = [ round(el, 1) for el in meas_centroid]
            delta = centroid - desired_centroid
            print("Delta vector (actual - desired): ", delta)

            if abs(delta) <= tol:
                break
            if n == 10:
                self.show_warning("Warning!",
                                  message = "Laser could not be centered within the allowed iterations.")
                return
            rel_move_x = - delta[0] * mov_unit
            rel_move_y = delta[1] * mov_unit
            self.motors.rollmove.move_rel(distance = rel_move_x)
            self.waitformoveend()
            self.motors.pitchmove.move_rel(distance = rel_move_y)
            self.waitformoveend()
            n += 1
        # Resetting to original state:
        self.laser.serialmessage(original_laser_power)
        self.motors.xmove.move_rel(distance = - self.length/2)
        self.motors.X.setjogspeed(original_speed)
        print("Laser correctly centered!")
        return

    def _create_meRealTime_plotter(self, bottom_label="Time", bottom_units="s",
                                   left_label=None, left_units=None):
        plot = RealTime_plotter()
        plot.setLabels(bottom_label=bottom_label,
                       bottom_units=bottom_units,
                       left_label=left_label,
                       left_units=left_units)
        plot.plotWidget.showGrid(x=True, y=True)
        return plot
    def _add_meplot(self, RT_plot, meframe):
        """

        :param RT_plot: a RealTime_plotter object
        :param meframe: a frame of the GUI where the plot should be added into
        :return:
        """
        if not isinstance(RT_plot, RealTime_plotter):
            title = "Incorrect object!"
            message = "Cannot add the plot, not the correct Type"
            self.show_warning(title = title, message = message)
            return False
        layout = meframe.layout()
        if layout is None:
            layout = QVBoxLayout(meframe)
            layout.setContentsMargins(0,0,0,0)
        layout.addWidget(RT_plot)
        return True

    def _make_and_place(self, frame, left_label=None, left_units=None):
        plot = self._create_meRealTime_plotter(left_label=left_label,
                                               left_units=left_units)
        self._add_meplot(plot, frame)
        return plot

    def initStab_meas(self):
        """
        Plots to be initiated:
        xPos_vsTime -> self.xPos
        yPos_vsTime -> self.yPos
        centroidX -> centroidX_vsTime
        centroidY -> centroidY_vsTime
        :return:
        """
        self.plot_list = []
        inited_plots =[]
        self.xPos = self._make_and_place(self.gui.xPos_vsTime,
                                         left_label = "X carriage position",
                                         left_units=f"{MICRON}"
                                         )
        self.plot_list.append(self.xPos)

        self.yPos = self._make_and_place(self.gui.yPos_vsTime,
                                         left_label = "Y carriage position",
                                         left_units = f"{MICRON}"
                                         )
        self.plot_list.append(self.yPos)

        self.centroidX = self._make_and_place(self.gui.centroidX_vsTime,
                                              left_label = "Centroid X position",
                                              left_units =f"{MICRON}"
                                              )
        self.plot_list.append(self.centroidX)

        self.centroidY = self._make_and_place(self.gui.centroidY_vsTime,
                                              left_label = "Centroid Y position",
                                              left_units=f"{MICRON}"
                                              )
        self.plot_list.append(self.centroidY)
        #print("Stability plots initialized")
        self.stab_names = ("xPos", "yPos", "centroidX", "centroidY")
        self.stab_plotters = {
            "xPos": self.xPos, "yPos": self.yPos,
            "centroidX": self.centroidX, "centroidY": self.centroidY,
        }
        self.series = {}
        for name, plotter in self.stab_plotters.items():
            self.series[name] = plotter.addPlot(
                MyPlot(color='b', width=2, symbol='o', symbolSize=5, name=name)
            )

    def initCameraTab(self):
        #print("Inside Init camera tab")
        #print("Instantiating detector...")
        self.camViewer = CamViewer(self.detector)

        #print("Done!")

        #print("Adding camera to the main GUI...")

        CamTabLayout = QtWidgets.QVBoxLayout(self.gui.cam_tab)
        CamTabLayout.addWidget(self.camViewer)
        #print("Done")

        self.gui.cam_tab.setLayout(CamTabLayout)


    def show_warning(self, title, message):
        warning = myWarningBox(
            title=title,
            message=message,
            parent=self
        )
        warning.show_warning()

    def closeEvent(self, event):
        self.Stab_measurement.stop()
        if hasattr(self, 'camViewer') and self.camViewer.camera:
            self.camViewer.camera.closecam()
        event.accept()

if __name__ == "__main__":
    app = QtWidgets.QApplication(sys.argv)
    window = StabControls(None)
    window.show()
    sys.exit(app.exec_())