# Simulated PLR Application

Simulated PLR Application running code developed for opeating Festo Modules for Chory Lab at Duke University

## To Run Demo

Edit the code in protocols.py to turn off simulation mode once you have tested in simulation.

In one terminal:

python ../plr-application/protocols.py

In a second terminal:

uv run ../flat-server/main.py

## Simulating

Use `simulating=True` in the backend constructor to show where the different axes will move in both machine and PLR coordinates.

## Jogging

Use the `interactive_jog_demo()` protocol to calibrate and test robot movements. You can use this to precisely locate
resources in real space, and then run simulations to test that the axes will move to those positions.
