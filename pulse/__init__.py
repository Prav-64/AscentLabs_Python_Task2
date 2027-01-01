import logging
import os

# set PULSE_LOG=1 to see the errors the app recovers from
if os.environ.get("PULSE_LOG"):
    logging.basicConfig(format="%(asctime)s %(name)s: %(message)s")
    logging.getLogger(__name__).setLevel(logging.DEBUG)
