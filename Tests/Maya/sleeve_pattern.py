"""Original, connected long-sleeved pattern. All distances in Maya centimetres."""
from collections import Counter
import math

from graded import altitude, edges, refine_pair
from refine import Refinement

# Height, half width, half depth. Both profiles have a six-interval armhole.
BODY = [(66, 17, 11), (78, 17.4, 11.5), (86, 17, 11.4),
        (94, 16, 10.6), (102, 15.0, 10), (111, 15.1, 10.1),
        (118, 16.0, 10.7), (124, 17.2, 11.6),
        (128.5, 18.1, 12), (131, 18.6, 12.2), (133.5, 19.2, 12.2),
        (136, 19.5, 11.9), (138.5, 19.8, 11.4),
        (141, 19.6, 9.4), (143.5, 16.4, 7.6),
        (144.7, 10.5, 6.7), (146.3, 6.2, 5.4), (150, 5.7, 5.2), (157, 5.5, 5.1)]
SHIRT = [(83, 20.3, 14.5), (86, 20.2, 14.4), (90, 20.1, 14.2),
         (94, 19.6, 13.9), (98, 19.0, 13.4), (102, 18.9, 13.2),
         (106, 18.7, 13.2), (110, 18.5, 13.3), (114, 18.6, 13.6),
         (118, 19.2, 14.1), (122, 19.9, 14.5),
         (126, 20.5, 14.7), (129.5, 21, 14.7), (133, 21.5, 14.8),
         (136.5, 21.8, 14.5), (140, 21.9, 13.5),
         (143.2, 21.3, 12.2), (146, 18.6, 10.8),
         (147, 15.4, 9.8), (148, 12.1, 8.8), (148.6, 8.2, 7.5)]
# Distance along the arm from the shoulder and two radii.
ARM = [(5.5, 6.5, 6.5), (8, 6.0, 6.0), (12, 5.4, 5.5), (16, 5.0, 5.2),
       (20, 4.65, 4.9), (23, 4.25, 4.5), (26, 4.0, 4.15), (28, 4.05, 4.05),
       (30, 4.1, 3.95), (32, 4.0, 4.05), (34, 4.05, 4.22),
       (37, 4.15, 4.4), (41, 3.9, 4), (45, 3.55, 3.6), (50, 3.05, 3.2),
       (55, 2.75, 2.93), (58, 2.6, 3.0), (61, 2.45, 3.35), (64, 2.0, 3.8),
       (68, 1.65, 3.85), (72, 1.5, 3.3), (75, 1.25, 2.25), (76.5, .75, 1.4)]
SLEEVE = [(7, 8.9, 8.9), (10, 8.3, 8.25), (13, 7.75, 7.6),
          (16, 7.4, 7.3), (19, 7.1, 7.1), (22, 6.85, 6.85), (25, 6.6, 6.7),
          (27.5, 6.5, 6.6), (30, 6.5, 6.5), (32.5, 6.45, 6.45),
          (35, 6.4, 6.4), (38, 6.35, 6.4), (41, 6.2, 6.3),
          (44, 6.0, 6.1), (47, 5.8, 5.9), (50, 5.55, 5.7),
          (53, 5.25, 5.4), (55.5, 5.05, 5.1), (57.5, 4.9, 4.95)]
SHOULDER_X = 18.0
SHOULDER_Y = 136.0
DROP = 14.0
ELBOW = 30.0
WRIST = 58.0
COLUMNS = 40
AROUND = 24


def smooth(x, lo, hi):
    v = max(0., min(1., (x-lo)/(hi-lo)))
    return v*v*(3-2*v)


def arm_point(sign, distance, y=0., z=0.):
    a = math.radians(DROP)
    # Ease into the mounting angle next to the armpit.
    return (sign*(SHOULDER_X+math.cos(a)*distance+math.sin(a)*y),
            SHOULDER_Y-math.sin(a)*distance+math.cos(a)*y, z)


def rim(row, column):
    """Walk the removed torso patch boundary in its original winding, from below."""
    i, j = column, row
    for di, dj, n in ((1,0,3), (0,1,6), (-1,0,6), (0,-1,6), (1,0,3)):
        for _ in range(n):
            yield j, i
            i, j = i+di, j+dj
    assert (j,i) == (row,column)


class Pattern:
    def __init__(self, garment):
        self.garment = garment
        self.points, self.faces, self.tags, self.regions = [], [], [], []
        self.uv, self.uv_faces, self.uv_ids = [], [], {}
        self.torso = {}
        self.rings = {}
        self.collar = []
        self.hem = []
        self.trunk()
        for sign in (1,-1):
            self.arm(sign)
        self.check()

    def point(self, position, tag):
        self.points.append(position)
        self.tags.append(tag)
        return len(self.points)-1

    def texcoord(self, chart, vertex, coord):
        key = chart, vertex
        if key not in self.uv_ids:
            self.uv_ids[key] = len(self.uv)
            self.uv.append(coord)
        return self.uv_ids[key]

    def polygon(self, chart, corners, flip):
        options = [[(0,1,2),(0,2,3)], [(0,1,3),(1,2,3)]]
        height = [min(altitude([self.points[corners[v][0]] for v in f]) for f in pair)
                  for pair in options]
        if min(height) < .85*max(height):
            flip = height[0] < height[1]
        for tri in options[flip]:
            self.faces.append(tuple(corners[i][0] for i in tri))
            self.uv_faces.append(tuple(corners[i][1] for i in tri))
            self.regions.append(chart)

    def trunk(self):
        profile = SHIRT if self.garment else BODY
        low = self.low = 11 if self.garment else 8
        last = len(profile)-1
        def corner(row, col):
            key = row, col % COLUMNS
            if key not in self.torso:
                a = (key[1]/COLUMNS-.5)*math.tau
                y, rx, rz = profile[row]
                if self.garment:
                    y += (.6*math.cos(2*a)+.18*math.sin(5*a))*max(0,1-row/4)
                    y -= 2.25*max(0,math.cos(a))**4*max(0,1-(last-row)/3)
                pos = (rx*math.sin(a),y,rz*math.cos(a))
                idx = self.torso[key] = self.point(pos, (0,row,key[1]))
                if row >= last-1:
                    self.collar.append(idx)
                if row == 0:
                    self.hem.append(idx)
            uv = (.025+.95*col/COLUMNS, .45+.53*row/last)
            return self.torso[key], self.texcoord(0, (row,col), uv)
        for j in range(last):
            for i in range(COLUMNS):
                if low <= j < low+6 and any(c-3 <= i < c+3 for c in (10,30)):
                    continue
                points = [corner(*rc) for rc in ((j,i),(j,i+1),(j+1,i+1),(j+1,i))]
                self.polygon(0, points, (i+j)%2)

    def arm(self, sign):
        border = [self.torso[rc] for rc in rim(self.low, 30 if sign > 0 else 10)]
        profile = SLEEVE if self.garment else ARM
        rings = self.rings[sign] = [border]
        for j, (s, ry, rz) in enumerate(profile, 1):
            row = []
            for i in range(AROUND):
                a = math.tau*i/AROUND
                pos = arm_point(sign, s, -math.cos(a)*ry, -sign*math.sin(a)*rz)
                row.append(self.point(pos,(sign,s,i)))
            rings.append(row)
        def corner(j,i):
            uv = ((.02 if sign == 1 else .515)+.465*j/len(profile), .419-.395*i/AROUND)
            return rings[j][i%AROUND], self.texcoord(sign,(j,i),uv)
        for j in range(len(profile)):
            for i in range(AROUND):
                coords = ((j,i),(j,i+1),(j+1,i+1),(j+1,i))
                self.polygon(sign,[corner(*rc) for rc in coords], (i+j)%2)

    def check(self):
        directed = Counter((a,b) for f in self.faces for a,b in zip(f,f[1:]+f[:1]))
        assert set(directed.values()) == {1}
        assert sum((b,a) not in directed for a,b in directed) == 2*COLUMNS+2*AROUND
        assert len(self.points)-len({e for f in self.faces for e in edges(f)})+len(self.faces) == -2
        assert set(range(len(self.points))) == {i for t in self.faces for i in t}
        assert set(range(len(self.uv))) == {i for t in self.uv_faces for i in t}
        assert max(max(coord) for coord in self.uv) < 1 and min(min(coord) for coord in self.uv) > 0
        for f in self.uv_faces:
            a,b,c = (self.uv[i] for i in f)
            assert (b[0]-a[0])*(c[1]-a[1]) > (b[1]-a[1])*(c[0]-a[0])

    def refine(self, n=1, minimum_mm=0.):
        if minimum_mm:
            return refine_pair(self.points, self.faces, len(self.uv), self.uv_faces, n, minimum_mm/10)
        return Refinement(len(self.points),self.faces,n), Refinement(len(self.uv),self.uv_faces,n)


if __name__ == "__main__":
    for garment in (False, True):
        pattern = Pattern(garment)
        print("Garment",garment,"vertices",len(pattern.points),"faces",len(pattern.faces))
        local = [(10*altitude([pattern.points[i] for i in f]),j) for j,f in enumerate(pattern.faces)]
        for mm,j in sorted(local)[:3]:
            print("altitude mm", round(mm,3), j, [pattern.tags[i] for i in pattern.faces[j]])
