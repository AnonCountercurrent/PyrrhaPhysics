"""Fixed sample and holdout paths shared by Maya and independent checks."""

# Relative joint angles in degrees. Elbow flexes toward the front (+Z).
SAMPLES = {"Neutral": (0,0,0), "Flex45": (45,0,0), "Flex90": (90,0,0),
           "Flex120": (120,0,0), "Raise": (0,32,0), "Turn": (0,0,32)}
HOLDOUT = {"Flex22": (22.5,0,0), "Flex67": (67.5,0,0), "Flex105": (105,0,0),
           "Combined": (75,24,22), "Return90": (90,0,0)}
POSES = {**SAMPLES, **HOLDOUT}
DRIVERS = ("Left_Elbow.rotateY", "Left_Shoulder.rotateZ", "Spine.rotateY")


def keys(name, start=24, arrival=72, end=120):
    if not 0 <= start < arrival <= end:
        raise ValueError("Use a non-empty transition followed by a hold")
    samples = [(0,SAMPLES["Neutral"])]
    if start:
        samples.append((start,SAMPLES["Neutral"]))
    if name == "Return90":
        middle = start+round(.65*(arrival-start))
        if not start < middle < arrival:
            raise ValueError("Turnaround needs two intervals")
        samples.append((middle,SAMPLES["Flex120"]))
    samples.append((arrival,POSES[name]))
    if end > arrival:
        samples.append((end,POSES[name]))
    return samples
