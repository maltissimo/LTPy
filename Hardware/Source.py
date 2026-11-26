from Hardware.obis_commands import *
from Communication.MCL import *


class Laser (SerialConn):
    def __init__(self, comms_on="OFF", is_on="OFF", wlength=0.0,
                 pow_level=None, cur_level=None,
                 p_low_lim=None, p_high_lim=None, op_mode=None):
        super().__init__()
        self.comms_on = comms_on
        self.is_on = self.serialmessage(isLASON).strip()

        response = self.serialmessage(isHSHAKE).strip()
        if response == "OFF":
            self.turnON(HSHAKE)
        self.comms_on = "ON"

        self.wlength = self.serialmessage(isWLENGTH).strip()
        self.pow_level = self.serialmessage(isOUTPOWLEVEL).strip()
        self.cur_level = self.serialmessage(isOUTCURLEVEL).strip()
        self.p_low_lim = self.serialmessage(isPOWLOWLIM).strip()
        self.p_high_lim = self.serialmessage(isPOWHIGHLIM).strip()
        self.op_mode = self.serialmessage(isLASOPMODE).strip()

    def __str__(self):
        return f"Laser: Comms = {self.comms_on}, laser on ={self.is_on}, wavelength = {self.wlength}, power level = {self.power_level},\
                current = {self.cur_level}, Power lower limit = {self.p_low_lim}, Power High Limit = {self.p_high_lim}"

    def turnON(self, pycommand):
        """
        Switches the property specified in pycommand ON

        :param pycommand: a python-translated SCPI command
        :return:
        """
        if pycommand[-1] == '?':
          command = (pycommand[:-1] + " ON")
        else:
            command = (pycommand + ' ON')
        self.serialsend(command)
        #self.serialread() # added this otherwise the next .serialmessage will return a bit of garbage (specifically 'OK\r\n)
        self.is_on = "ON"

    def turnOFF(self, pycommand):
        """
        Switches the property specified in pycommand OFF

        :param pycommand: a python-translated SCPI command
        :return:
        """
        if pycommand[-1] == '?':
            command = (pycommand[:-1] + " OFF")
        else:
            command = (pycommand + ' OFF')
        self.serialsend(command)
        #self.serialread()
        self.is_on = "OFF"

    def set_power(self, power, keep_in_cwp=True, settle_timeout=5.0, tol=0.0002):
        """
        Sets laser power level, expects mW.
        If keep_in_cwp=True, remains in CWP mode.
        If keep_in_cwp=False, captures stabilized operating current and applies it to CWC mode.
        """
        power_w = float(power) / 1000

        # Always set power in CWP, where the setpoint is actually regulated
        if self.serialmessage(isLASOPMODE).strip() != "CWP":
            self.serialmessage(LASOPMODEINTCWP)

        ack = self.serialmessage(f"{LASPOWLEVEL} {power_w:.5f}")
        if "ERR" in ack:
            raise ValueError(f"OBIS rejected power setpoint: {ack}")

        # Wait for the loop to settle instead of a fixed 0.5 s
        t0 = time.time()
        while time.time() - t0 < settle_timeout:
            p = float(self.serialmessage(isOUTPOWLEVEL))
            if abs(p - power_w) <= max(tol * power_w, 1e-5):
                break
            time.sleep(0.2)

        # Only now freeze the current
        if not keep_in_cwp:
            self.serialmessage(LASOPMODEINTCWC)

        self.op_mode = self.serialmessage(isLASOPMODE).strip()
        self.pow_level = float(self.serialmessage(isOUTPOWLEVEL))
        self.cur_level = float(self.serialmessage(isOUTCURLEVEL))

    @synchronized_method
    def get_all_status(self):
        status = {}
        status['current'] = self.serialmessage(isOUTCURLEVEL)
        status['power_preset'] = self.serialmessage(isLASPOWLEVEL)
        status['power'] = self.serialmessage(isOUTPOWLEVEL)
        status['wlength'] = self.wlength
        status['comms'] = self.serialmessage(isHSHAKE)
        status['is_on'] = self.is_on
        return status

    """def show(self):
        self.show()"""


