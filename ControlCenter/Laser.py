import sys
from Graphics.Base_Classes_graphics.Laser_GUI import *
from ControlCenter.Control_Utilities import Utilities as Uti
from Hardware.Source import *
from ControlCenter.MultiThreading import *
from Graphics.Base_Classes_graphics.BaseClasses import myWarningBox

class LaserControl(QtWidgets.QMainWindow):

    def __init__(self):
        super().__init__()

        #Create an instance of the Laser_GUI class:
        self.gui = Ui_LaserController()
        self.gui.setupUi(self)

        #Creating an instance of the laser class:
        self.source = Uti.create(my_object= "laser")
        self.laserON = self.source.is_on
        self.warning = myWarningBox()


        """self.timer = QTimer()
        self.timer.start(100)  #Updating every 100 ms.
        self.timer.timeout.connect(self.update_all) # connects to the update_all method""" # Commented out MA 20250220

        #Connect the various bits in the UI:
        self.gui.pushButton.clicked.connect(self.toggle_laser)
        self.gui.power_input_field.returnPressed.connect(self.setLaserPower)
        self.gui.sel_const_cur.toggled.connect(self.setConstantCurrent)
        self.gui.sel_const_pow.toggled.connect(self.setConstantPower)
        #self.show()

        #Check what mode is the laser currently On:
        self.check_op_status()

        # Create worker thread, calling self.source.get_all_status() every 100 ms.
        self.monitor_thread = WorkerThread(task=self.source.get_all_status, sleep_time=150)
        self.monitor_thread.update_signal.connect(self.update_gui)
        self.monitor_thread.error_signal.connect(lambda e: (self.warning.setText(e), self.warning.show_warning()))
        self.monitor_thread.begin_signal.connect(lambda: print("Monitoring started"))
        self.monitor_thread.end_signal.connect(lambda: print("Monitoring Stopped"))
        self.monitor_thread.start()
        self.setConstantCurrent()

    def check_op_status(self):
        """
        Checking laser conditions at class initialization
        :return:
        """
        op_status = self.source.op_mode
        print(f"Current Obis Laser operating status: {op_status}")
        self.gui.sel_const_cur.blockSignals(True)
        self.gui.sel_const_pow.blockSignals(True)
        try:
            if op_status == "CWP":
                self.gui.sel_const_pow.setChecked(True)
            else:
                self.gui.sel_const_cur.setChecked(True)
        finally:
            self.gui.sel_const_cur.blockSignals(False)
            self.gui.sel_const_pow.blockSignals(False)

        #setting default op mode into CWC
        if op_status != "CWC":
            self.gui.sel_const_cur.click()
            self.setConstantCurrent()
            print("Default laser operational mode set to Constant Current")
        """elif op_status == "CWP":
            self.gui.sel_const_pow.click()"""


    def update_gui(self, status):
        """
        slots that receives the status dictionary emitted by the worker thread
        :param status: a dictionary from source.get_all_status()
        :return:
        """
        if "error" in status:
            self.warning.setText(status['error'])
            self.warning.show_warning()
            return

        self.gui.cur_display.updateValue(status.get("current", "N/A"))
        self.gui.int_display.updateValue(status.get("power", "N/A"))
        self.gui.wlength_display.updateValue(status.get("wlength", "N/A"))
        #Update slider based on power preset value.
        power_preset = status.get("power_preset", 0)
        #self.gui.horizontalSlider.setValue((self.slider_value(power_preset)))
        #Update comms_label:
        comms = status.get("comms", "OFF")
        if comms =="ON":
            self.gui.comms_onoff.setText("ON")
            self.gui.comms_onoff.turn_green()
        else:
            self.gui.comms_onoff.setText("OFF")
            self.gui.comms_onoff.turn_red()
        #Update laser on/off label:
        if status.get("is_on", "OFF") == "ON":
            self.gui.laser_onoff.setText("ON")
            self.gui.laser_onoff.turn_green()
            self.laserON = True
        else:
            self.gui.laser_onoff.setText("OFF")
            self.gui.laser_onoff.turn_red()
            self.laserON = False

    def update_comms_label(self):
        if self.source.serialmessage(isHSHAKE) =="ON":
            self.gui.comms_onoff.setText("ON")
            self.gui.comms_onoff.turn_green()
        elif self.source.serialmessage(isHSHAKE) == "OFF":
            self.gui.comms_onoff.setText("OFF")
            self.gui.comms_onoff.turn_red()

    def update_laser_label(self):
        if self.source.is_on == "ON":
            self.gui.laser_onoff.setText("ON")
            self.gui.laser_onoff.turn_green()
            self.laserON = True
        elif self.source.is_on == "OFF":
            self.gui.laser_onoff.setText("OFF")
            self.gui.laser_onoff.turn_red()
            self.laserON = False

    def toggle_laser(self):
        if self.source.is_on == "ON":
            self.source.turnOFF(LASON)
            self.source.is_on = "OFF"
            self.gui.int_display.updateValue("0.000")
        elif self.source.is_on == "OFF":
            pow = 0.5 * float(self.source.p_high_lim)
            #self.source.set_power(pow) # sets the POWer Level preset to 50% of max power
            self.source.turnON(LASON)
            self.source.is_on = "ON"

    def setLaserPower(self):
        mypower = float(self.gui.power_input_field.text())
        print(f"Seting power from GUI to: {mypower}  ")# this is in mW from user now.
        self.gui.power_input_field.clear()
        mykeep = self.gui.sel_const_pow.isChecked()
        self.source.set_power(mypower)
        self.gui.power_preset_display.setText(f"{mypower:.2f}")


    def setConstantCurrent(self):
        if self.gui.sel_const_cur.isChecked():
            self.source.serialmessage(LASOPMODEINTCWC)

    def setConstantPower(self):
        self.source.serialmessage(LASOPMODEINTCWP)

    def int_low_high(self):
        low = float(self.source.p_low_lim)
        high = float(self.source.p_high_lim)
        return ([low, high])

    def get_actual_int(self):

        return (self.source.pow_level)

    def getwlength(self):

        return (self.source.wlength)

    def curlevel(self):
        return (self.source.cur_level)


    def update_all(self):
        current = self.source.serialmessage(isOUTCURLEVEL)
        power_preset = self.source.serialmessage(isLASPOWLEVEL)
        power = self.source.serialmessage(isOUTPOWLEVEL)
        self.gui.cur_display.updateValue(current)  # updating laser current
        self.gui.int_display.updateValue(power)  # updating laser intensity
        self.gui.wlength_display.updateValue(self.getwlength())  # updating wavelength
        #self.gui.horizontalSlider.setValue(self.slider_value(power_preset))
        self.update_comms_label()  # updating comms label
        self.update_laser_label()  # updating laser label


if __name__ == "__main__":
    app = QtWidgets.QApplication(sys.argv)
    window = LaserControl()
    window.show()
    sys.exit(app.exec_())
