# Calibration Instructions

Calibrating your robot consists of the following iteration loop:
* Run a simulated test of your protocol and check what positions your script is targeting (these are printed out in simulation)
* Run the interactive jog tool to manually jog the pipettor or gripper to the first position your script is targeting
* Record the motor positions recorded at the final position in the jog tool
* Change the relevant plate or tip holder position in your deck configuration to correct for any offset between the simulated robot movement and the target position reached during the jog
* Confirm that the simulated robot script reports going to the same position as the jog tool. If they don't, keep changing the deck layout configuration until they match.
* Repeat for all plate holder and tip holder positions

We only have to manually calibrate one position for each plate holder and tip holder, since internal well offsets are already specified
in the PyLabRobot defintions for labware. As long as your simulated target coordinates and your interactive jog coordinates match,
the robot will reliably move to the target you specified, so you only need to jog to each position once to get the target coordinates.