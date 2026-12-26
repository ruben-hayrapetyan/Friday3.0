import os

# Friday's matrices are small. numpy on Linux shares each sum out among every core, and on a busy computer they wait for
# one another: adding a to-do held the database for 1.9 seconds (26 Dec). Said before numpy is there to read it.
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
