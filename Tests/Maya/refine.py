"""Exact integer subdivision of a triangle index stream for test fixtures.

Run once for shared mesh vertices, once for independently indexed UV corners.
Original samples keep their indices. Edge samples are shared by both faces.
"""


class Refinement:
    def __init__(self, size, faces, segments):
        if type(segments) is not int or not 1 <= segments <= 64:
            raise ValueError("Use 1 to 64 segments per edge.")
        if size < 3 or not faces:
            raise ValueError("Missing triangle surface.")
        self.segments = n = segments
        self.size = size
        self.faces = []
        self.parents = [((i,n),) for i in range(size)]
        self.barycentric = [None]*size
        vertices = {key: i for i,key in enumerate(self.parents)}

        def vertex(u, v):
            bary = (n-u-v, u, v)
            key = tuple(sorted((i, w) for i,w in zip(face, bary) if w))
            if key not in vertices:
                vertices[key] = len(self.parents)
                self.parents.append(key)
                self.barycentric.append(None)
            index = vertices[key]
            if self.barycentric[index] is None:
                self.barycentric[index] = (source, *bary)
            return index

        for source, face in enumerate(faces):
            if len(face) != 3 or len(set(face)) != 3 or min(face) < 0 or max(face) >= size:
                raise ValueError("Invalid source triangle.")
            grid = {(u,v): vertex(u,v) for u in range(n+1) for v in range(n-u+1)}
            for u in range(n):
                for v in range(n-u):
                    b, c = grid[u+1,v], grid[u,v+1]
                    self.faces.append((grid[u,v], b, c))
                    if u+v+1 < n:
                        self.faces.append((b, grid[u+1,v+1], c))
        if any(b is None for b in self.barycentric):
            raise ValueError("Isolated source vertex.")

    def scalars(self, values):
        if len(values) != self.size:
            raise ValueError("Scalar count mismatch.")
        return list(values)+[sum(values[i]*w for i,w in parents)/self.segments
                             for parents in self.parents[self.size:]]

    def vectors(self, values):
        return list(zip(*(self.scalars(seq) for seq in zip(*values))))


def test_refinement():
    points = [(0,0), (1,0), (1,1), (0,1)]
    faces = [(0,1,2), (0,2,3)]
    uv = [(0,1,2), (3,4,5)]
    for n in (1,2,3,4,9,10):
        mesh = Refinement(4, faces, n)
        cut = Refinement(6, uv, n)
        assert len(mesh.faces) == len(cut.faces) == 2*n*n
        assert len(mesh.parents) == (n+1)**2
        assert len(cut.parents) == (n+1)*(n+2)
        xy = mesh.vectors(points)
        assert xy[:4] == points
        field = mesh.scalars([p[0]+2*p[1] for p in points])
        for (x,y), value, parents in zip(xy, field, mesh.parents):
            assert abs(x+2*y-value) < 1e-12 and sum(w for _,w in parents) == n
        tangent = cut.vectors([points[i] for f in faces for i in f])
        edges = {}
        for k, ((i,j,l), uvs) in enumerate(zip(mesh.faces, cut.faces)):
            a, b, c = xy[i],xy[j],xy[l]
            twice_area = (b[0]-a[0])*(c[1]-a[1]) - (b[1]-a[1])*(c[0]-a[0])
            assert abs(twice_area - 1/n**2) < 1e-12
            assert [a,b,c] == [tangent[j] for j in uvs]
            for x,y in ((i,j),(j,l),(l,i)):
                assert (x,y) not in edges
                edges[x,y] = k
        assert sum((b,a) not in edges for a,b in edges) == 4*n
        for point,(tri,a,b,c) in zip(xy,mesh.barycentric):
            assert a+b+c == n and min(a,b,c) >= 0
            expected = tuple(sum(points[v][k]*w for v,w in zip(faces[tri], (a,b,c)))/n for k in (0,1))
            assert point == expected
    for size,triangles,n in [(4,faces,0), (4,faces,1.5), (5,faces,2), (4,[(0,2,4)],1), (3,[(1,1,0)],4)]:
        try:
            Refinement(size,triangles,n)
        except ValueError:
            continue
        raise AssertionError("Accepted a malformed surface or invalid segment count")


if __name__ == "__main__":
    test_refinement()
    print("Refined triangles and independently indexed attributes verified.")
