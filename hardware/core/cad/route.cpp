// Grid router for the core board: rip-up and re-route with rising cost for shared copper.
//
// Deterministic: the same input gives the same tracks. route.py writes the input from layout.py, runs this and stores
// the result in routes.json. KiCad's design rules check decides, not this program.
//
// Grid 0.1 mm in panel coordinates. Layers 0 F.Cu, 1 In1.Cu, 2 B.Cu. In2.Cu is the solid ground plane and is never routed.
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <fstream>
#include <iostream>
#include <map>
#include <queue>
#include <string>
#include <vector>
using namespace std;

const double STEP = 0.1, CLEAR = 0.2, VIA_R = 0.3;
const int LAYERS = 3;
struct Shape { int kind; double a, b, c, d; };                                  // 0 circle x y r; 1 rectangle x0 y0 x1 y1
struct Pad { int net, layers; Shape s; };                                       // layers: bit mask
struct Route { string name; int net, cls, layers, plane; double via; vector<int> pads; };   // plane 1: one stub from a pad to a via
struct Piece { vector<int> cells; };
struct Result { vector<Piece> pieces; vector<int> vias; };

int W, H; double X0, Y0, X1, Y1;
vector<double> half;                                                            // half width of every track class; the last entry is the via
inline int id(int l, int x, int y) { return (l * H + y) * W + x; }

double away(const Shape &s, double x, double y) {                               // distance from a point to a shape, 0 inside
    if (s.kind == 0) return max(0.0, hypot(x - s.a, y - s.b) - s.c);
    double dx = max({s.a - x, x - s.c, 0.0}), dy = max({s.b - y, y - s.d, 0.0});
    return hypot(dx, dy);
}

int main(int argc, char **argv) {
    ifstream in(argv[1]);
    int classes, pads, routes, blocks, soft;
    in >> X0 >> Y0 >> X1 >> Y1 >> classes;
    half.resize(classes + 1);
    for (int i = 0; i < classes; i++) in >> half[i];
    half[classes] = VIA_R;
    const int V = classes, K = classes + 1;
    W = (int)ceil(X1 / STEP) + 1; H = (int)ceil(Y1 / STEP) + 1;
    const int N = W * H * LAYERS;
    in >> pads;
    vector<Pad> P(pads);
    for (auto &p : P) in >> p.net >> p.layers >> p.s.kind >> p.s.a >> p.s.b >> p.s.c >> p.s.d;
    in >> blocks;                                                               // keep-out shapes: layers mask, shape, 1 = vias only
    struct Block { int layers, vias; Shape s; };
    vector<Block> B(blocks);
    for (auto &b : B) in >> b.layers >> b.vias >> b.s.kind >> b.s.a >> b.s.b >> b.s.c >> b.s.d;
    in >> routes;
    vector<Route> R(routes);
    for (auto &r : R) { int n; in >> r.name >> r.net >> r.cls >> r.layers >> r.plane >> r.via >> n; r.pads.resize(n); for (int &p : r.pads) in >> p; }
    in >> soft;                                                                 // extra cost for listed routes near a shape
    struct Soft { double cost, reach; int layers; Shape s; vector<int> who; };
    vector<Soft> S(soft);
    for (auto &s : S) { int n; in >> s.cost >> s.reach >> s.layers >> s.s.kind >> s.s.a >> s.s.b >> s.s.c >> s.s.d >> n; s.who.resize(n); for (int &w : s.who) in >> w; }
    if (!in) { cerr << "bad input\n"; return 2; }

    // Fixed copper: -1 free, a net number when only that net may pass, -2 closed.
    vector<vector<int>> fixed(K, vector<int>(N, -1));
    auto mark = [&](int k, int l, const Shape &s, double reach, int net) {
        double x0 = (s.kind ? s.a : s.a - s.c) - reach, x1 = (s.kind ? s.c : s.a + s.c) + reach;
        double y0 = (s.kind ? s.b : s.b - s.c) - reach, y1 = (s.kind ? s.d : s.b + s.c) + reach;
        for (int y = max(0, (int)floor(y0 / STEP)); y <= min(H - 1, (int)ceil(y1 / STEP)); y++)
            for (int x = max(0, (int)floor(x0 / STEP)); x <= min(W - 1, (int)ceil(x1 / STEP)); x++)
                if (away(s, x * STEP, y * STEP) < reach - 1e-9) {
                    int &v = fixed[k][id(l, x, y)];
                    v = net == -2 || (v != -1 && v != net) ? -2 : net;
                }
    };
    for (int k = 0; k < K; k++)
        for (int l = 0; l < LAYERS; l++)
            for (int y = 0; y < H; y++)
                for (int x = 0; x < W; x++)
                    if (min({x * STEP - X0, X1 - x * STEP, y * STEP - Y0, Y1 - y * STEP}) < half[k] + 0.4 - 1e-9) fixed[k][id(l, x, y)] = -2;
    for (auto &p : P)
        for (int l = 0; l < LAYERS; l++)
            for (int k = 0; k < K; k++) {
                if (k == V) mark(k, l, p.s, VIA_R + 0.05, -2);                  // no via in any pad, own net included
                if (k == V ? true : (p.layers >> l & 1)) mark(k, l, p.s, half[k] + CLEAR, p.net);
            }
    for (auto &b : B)
        for (int k = 0; k < K; k++)
            for (int l = 0; l < LAYERS; l++)
                if (k == V || (!b.vias && (b.layers >> l & 1))) mark(k, l, b.s, half[k], -2);

    vector<vector<uint16_t>> used(K, vector<uint16_t>(N, 0));                   // copper of routed nets, grown for each class
    vector<float> history(N, 0.f);
    vector<vector<pair<int, int>>> disc(K * K);
    for (int a = 0; a < K; a++)
        for (int b = 0; b < K; b++) {
            double r = half[a] + half[b] + CLEAR;
            int n = (int)ceil(r / STEP);
            for (int y = -n; y <= n; y++) for (int x = -n; x <= n; x++) if (hypot(x, y) * STEP < r - 1e-9) disc[a * K + b].push_back({x, y});
        }
    auto stamp = [&](int cell, int k, int by) {                                 // k == V: a via, on every layer
        int l = cell / (W * H), y = cell / W % H, x = cell % W;
        for (int q = 0; q < K; q++)
            for (auto [dx, dy] : disc[k * K + q]) {
                int xx = x + dx, yy = y + dy;
                if (xx < 0 || yy < 0 || xx >= W || yy >= H) continue;
                if (k == V || q == V) { for (int m = 0; m < LAYERS; m++) if (k == V || q == V) used[q][id(m, xx, yy)] += by; }
                else used[q][id(l, xx, yy)] += by;
            }
    };
    auto apply = [&](const Route &r, const Result &res, int by) {
        for (auto &p : res.pieces) for (int c : p.cells) stamp(c, r.cls, by);
        for (int v : res.vias) stamp(v, V, by);
    };

    vector<Result> done(routes);
    vector<float> best(N), extra(N);
    vector<int> from(N), seen(N, 0), tree(N, 0);
    int round_id = 0, tree_id = 0;
    const float LAYER_COST[LAYERS] = {1.f, 2.2f, 1.f};
    static const int DX[8] = {1, -1, 0, 0, 1, 1, -1, -1}, DY[8] = {0, 0, 1, -1, 1, -1, 1, -1};
    double pressure = 0.5;

    auto route = [&](int ri) -> bool {
        Route &r = R[ri];
        Result res;
        fill(extra.begin(), extra.end(), 0.f);
        for (auto &s : S)
            if (find(s.who.begin(), s.who.end(), ri) != s.who.end()) {
                double reach = s.reach;
                for (int y = max(0, (int)((s.s.kind ? s.s.b : s.s.b - s.s.c) / STEP - reach / STEP)); y < min(H, (int)((s.s.kind ? s.s.d : s.s.b + s.s.c) / STEP + reach / STEP) + 2); y++)
                    for (int x = max(0, (int)((s.s.kind ? s.s.a : s.s.a - s.s.c) / STEP - reach / STEP)); x < min(W, (int)((s.s.kind ? s.s.c : s.s.a + s.s.c) / STEP + reach / STEP) + 2); x++)
                        if (away(s.s, x * STEP, y * STEP) < reach)
                            for (int l = 0; l < LAYERS; l++) if (s.layers >> l & 1) extra[id(l, x, y)] = max(extra[id(l, x, y)], (float)s.cost);
            }
        auto cells = [&](int pad, vector<int> &out) {
            const Shape &s = P[pad].s;
            double k = min(0.1, 0.5 * (s.kind ? min(s.c - s.a, s.d - s.b) : s.c));
            Shape t = s.kind ? Shape{1, s.a + k, s.b + k, s.c - k, s.d - k} : Shape{0, s.a, s.b, s.c - k, 0};
            for (int l = 0; l < LAYERS; l++)
                if ((P[pad].layers & r.layers) >> l & 1)
                    for (int y = (int)((s.kind ? s.b : s.b - s.c) / STEP); y <= (int)((s.kind ? s.d : s.b + s.c) / STEP) + 1; y++)
                        for (int x = (int)((s.kind ? s.a : s.a - s.c) / STEP); x <= (int)((s.kind ? s.c : s.a + s.c) / STEP) + 1; x++)
                            if (away(t, x * STEP, y * STEP) < 1e-6) out.push_back(id(l, x, y));
        };
        tree_id++;
        vector<int> sources, left(r.pads.begin() + (r.plane ? 0 : 1), r.pads.end());
        cells(r.pads[0], sources);
        for (int c : sources) tree[c] = tree_id;
        if (r.plane) left = {-1};
        while (!left.empty()) {
            round_id++;
            vector<pair<int, int>> goal;                                        // cell, index in left
            double gx0 = 1e9, gx1 = -1e9, gy0 = 1e9, gy1 = -1e9;
            map<int, int> target;
            if (!r.plane)
                for (int i = 0; i < (int)left.size(); i++) {
                    vector<int> c; cells(left[i], c);
                    for (int q : c) { target[q] = i; double x = q % W, y = q / W % H; gx0 = min(gx0, x); gx1 = max(gx1, x); gy0 = min(gy0, y); gy1 = max(gy1, y); }
                }
            vector<char> is(r.plane ? 0 : N, 0);
            for (auto &t : target) is[t.first] = 1;
            auto h = [&](int c) -> float {
                if (r.plane) return 0;
                double x = c % W, y = c / W % H, dx = max({gx0 - x, x - gx1, 0.0}), dy = max({gy0 - y, y - gy1, 0.0});
                return (float)(max(dx, dy) + 0.41421 * min(dx, dy));
            };
            priority_queue<pair<float, int>, vector<pair<float, int>>, greater<>> q;
            for (int c : sources) { seen[c] = round_id; best[c] = 0; from[c] = -1; q.push({h(c), c}); }
            auto open = [&](int k, int c) { int v = fixed[k][c]; return v == -1 || v == r.net; };
            int hit = -1; bool drop = false;
            while (!q.empty()) {
                auto [f, c] = q.top(); q.pop();
                if (f > best[c] + h(c) + 1e-4) continue;
                int l = c / (W * H), y = c / W % H, x = c % W;
                bool via_ok = open(V, c);
                if (r.plane) { if (c >= 0 && via_ok && fixed[V][c] != -2 && used[V][c] == 0) { hit = c; drop = true; break; } }
                else if (is[c]) { hit = c; break; }
                int p = from[c], pdx = 0, pdy = 0;
                if (p >= 0 && p / (W * H) == l) { pdx = x - p % W; pdy = y - p / W % H; }
                auto relax = [&](int n, float cost) {
                    float g = best[c] + cost;
                    if (seen[n] != round_id || g < best[n] - 1e-5) { seen[n] = round_id; best[n] = g; from[n] = c; q.push({g + h(n), n}); }
                };
                for (int d = 0; d < 8; d++) {
                    int xx = x + DX[d], yy = y + DY[d];
                    if (xx < 0 || yy < 0 || xx >= W || yy >= H) continue;
                    int n = id(l, xx, yy);
                    if (!open(r.cls, n)) continue;
                    if (tree[n] == tree_id) continue;
                    float len = d < 4 ? 1.f : 1.41421f;
                    float bend = (pdx || pdy) && (pdx != DX[d] || pdy != DY[d]) ? 0.6f : 0.f;
                    if (pdx * DX[d] + pdy * DY[d] < 0) bend = 6.f;
                    relax(n, len * (LAYER_COST[l] + extra[n] + history[n]) * (1.f + (float)pressure * used[r.cls][n]) + bend);
                }
                if (!r.plane && via_ok)
                    for (int m = 0; m < LAYERS; m++) {
                        if (m == l || !(r.layers >> m & 1)) continue;
                        int n = id(m, x, y);
                        if (!open(r.cls, n) || tree[n] == tree_id) continue;
                        relax(n, ((float)r.via + history[c]) * (1.f + (float)pressure * used[V][c]));
                    }
            }
            if (hit < 0) { cerr << "no path for " << r.name << "\n"; return false; }
            Piece piece;
            for (int c = hit;; c = from[c]) {
                int p = from[c];
                piece.cells.push_back(c);
                if (p < 0) break;
                if (p / (W * H) != c / (W * H)) { res.vias.push_back(id(0, c % W, c / W % H)); res.pieces.push_back(piece); piece.cells.clear(); }
            }
            res.pieces.push_back(piece);
            if (drop) { res.vias.push_back(id(0, hit % W, hit / W % H)); break; }
            int pad = left[target[hit]];
            left.erase(left.begin() + target[hit]);
            for (auto &pc : res.pieces) for (int c : pc.cells) if (tree[c] != tree_id) { tree[c] = tree_id; sources.push_back(c); }
            vector<int> c; cells(pad, c);
            for (int x : c) if (tree[x] != tree_id) { tree[x] = tree_id; sources.push_back(x); }
        }
        done[ri] = res;
        return true;
    };
    auto clashes = [&](int ri) {                                                // call while the route is stamped
        int n = 0;
        for (auto &p : done[ri].pieces) for (int c : p.cells) n += used[R[ri].cls][c] > 0;
        for (int v : done[ri].vias) n += used[V][v] > 0;
        return n;
    };
    int bad = 0;
    for (int it = 0; it < 120; it++) {
        bad = 0; int moved = 0;
        for (int i = 0; i < routes; i++) {
            if (it) { apply(R[i], done[i], -1); if (it > 2 && !clashes(i)) { apply(R[i], done[i], 1); continue; } }
            moved++;
            if (!route(i)) return 1;
            apply(R[i], done[i], 1);
        }
        vector<int> guilty;
        for (int i = 0; i < routes; i++) {
            apply(R[i], done[i], -1);
            if (clashes(i)) {
                bad++; guilty.push_back(i);
                for (auto &p : done[i].pieces) for (int c : p.cells) if (used[R[i].cls][c]) history[c] += 0.6f;
                for (int v : done[i].vias) if (used[V][v]) for (int l = 0; l < LAYERS; l++) history[v + l * W * H] += 0.6f;
            }
            apply(R[i], done[i], 1);
        }
        cerr << "pass " << it << ": moved " << moved << ", clashing " << bad;
        if (bad && bad < 9) for (int g : guilty) cerr << " " << R[g].name;
        cerr << "\n";
        if (!bad) break;
        pressure = min(pressure * 1.35, 60.0);
    }

    // Ground stitching: free places on a 4 mm raster, on both outer layers.
    int gnd; in >> gnd;
    vector<int> stitch;
    for (double gy = Y0 + 1.2; gy < Y1 - 1; gy += 4.0)
        for (double gx = X0 + 1.2; gx < X1 - 1; gx += 4.0) {
            int pick = -1; double d0 = 1.6;
            for (int y = (int)((gy - 1.5) / STEP); y <= (int)((gy + 1.5) / STEP); y++)
                for (int x = (int)((gx - 1.5) / STEP); x <= (int)((gx + 1.5) / STEP); x++) {
                    if (x < 0 || y < 0 || x >= W || y >= H) continue;
                    int c = id(0, x, y); double d = hypot(x * STEP - gx, y * STEP - gy);
                    if (d < d0 && fixed[V][c] == -1 && !used[V][c]) { d0 = d; pick = c; }
                }
            if (pick >= 0) { stitch.push_back(pick); stamp(pick, V, 1); }
        }
    ofstream out(argv[2]);
    for (int i = 0; i < routes; i++) {
        for (auto &p : done[i].pieces) {
            vector<int> k;
            for (int c : p.cells) {
                if (k.size() > 1) {
                    int a = k[k.size() - 2], b = k.back();
                    int s = c - b, t = b - a;
                    auto unit = [&](int u, int v, int &ux, int &uy) { ux = v % W - u % W; uy = v / W % H - u / W % H; int g = max(abs(ux), abs(uy)); ux /= g; uy /= g; };
                    int ax, ay, bx, by; (void)s; (void)t; unit(a, b, ax, ay); unit(b, c, bx, by);
                    if (ax == bx && ay == by) k.pop_back();
                }
                k.push_back(c);
            }
            if (k.size() < 2) continue;
            out << "track " << i << " " << k[0] / (W * H);
            for (int c : k) out << " " << c % W << " " << c / W % H;
            out << "\n";
        }
        for (int v : done[i].vias) out << "via " << i << " " << v % W << " " << v / W % H << "\n";
    }
    for (int v : stitch) out << "stitch " << v % W << " " << v / W % H << "\n";
    return bad ? 1 : 0;
}
