/**
 * Spreads a column of parts that is much taller than the window over several columns next to
 * each other, so that the whole picture roughly has the shape of the window.
 *
 * Every part then sits on one grid of rows. Lines run only in the gaps between rows and columns,
 * never behind a part. Lines to different parts never share a stretch, so where a line joins
 * another one, both go to the same part or come from the same part.
 */
export type Point = { x: number; y: number };
export type Wrapped = { positions: Map<string, Point>; routes: Map<string, Point[]> };
type Connection = { id: string; source: string; target: string };
type Cell = { rank: number; column: number; row: number };

/** Graphs whose columns have at most this many parts keep their usual layout. */
export const wrapLimit = 12;

const columnGap = 40;
const rankGap = 76;
const rowGap = 36;
const laneGap = 10;
const stub = 12;

/**
 * Positions (top left) and line routes when the tallest column has more than `wrapLimit` parts
 * and spreading it gives the picture a shape nearer to the window's, otherwise null. `centers`
 * are the centers from the usual layout, one column per distinct x.
 */
export function wrapLayout(
  centers: Map<string, Point>,
  connections: Connection[],
  aspect: number,
  card: { width: number; height: number },
): Wrapped | null {
  const xs = [...new Set([...centers.values()].map((center) => Math.round(center.x)))].sort(
    (a, b) => a - b,
  );
  const ranks: string[][] = xs.map(() => []);
  for (const [id, center] of centers) ranks[xs.indexOf(Math.round(center.x))]?.push(id);
  const centerY = (id: string) => centers.get(id)?.y ?? 0;
  for (const rank of ranks) rank.sort((a, b) => centerY(a) - centerY(b));
  const tallest = Math.max(0, ...ranks.map((rank) => rank.length));
  if (tallest <= wrapLimit) return null;

  // The number of rows that gives the picture the shape nearest to the window's.
  const misfit = (rows: number) => {
    const columns = ranks.reduce((sum, rank) => sum + Math.ceil(rank.length / rows), 0);
    const width =
      columns * card.width + (columns - ranks.length) * columnGap + (ranks.length - 1) * rankGap;
    const height = rows * card.height + (rows - 1) * rowGap;
    return Math.abs(Math.log(width / height / aspect));
  };
  let rows = tallest;
  for (let candidate = tallest - 1; candidate >= 2; candidate -= 1) {
    if (misfit(candidate) < misfit(rows)) rows = candidate;
  }
  if (rows >= tallest) return null;
  const columns = ranks.map((rank) => Math.ceil(rank.length / rows));

  // A spread column is filled row by row in the layout's order, so parts with the same
  // neighbours stay next to each other.
  const cells = new Map<string, Cell>();
  ranks.forEach((rank, index) => {
    const width = columns[index] ?? 1;
    if (width === 1) return;
    const first = Math.floor((rows - Math.ceil(rank.length / width)) / 2);
    rank.forEach((id, order) => {
      cells.set(id, { rank: index, column: order % width, row: first + Math.floor(order / width) });
    });
  });

  // Other columns keep their order, each part near the rows of its neighbours.
  const neighbours = new Map<string, string[]>();
  for (const { source, target } of connections) {
    neighbours.set(source, [...(neighbours.get(source) ?? []), target]);
    neighbours.set(target, [...(neighbours.get(target) ?? []), source]);
  }
  const ys = [...centers.values()].map((center) => center.y);
  const top = Math.min(...ys);
  const span = Math.max(...ys) - top;
  ranks.forEach((rank, index) => {
    if ((columns[index] ?? 1) > 1) return;
    const wanted = rank.map((id, order) => {
      const placed = (neighbours.get(id) ?? [])
        .map((other) => cells.get(other)?.row)
        .filter((row): row is number => row !== undefined);
      const row = placed.length
        ? placed.reduce((sum, value) => sum + value, 0) / placed.length
        : span
          ? ((centerY(id) - top) / span) * (rows - 1)
          : 0;
      return { id, row, order };
    });
    wanted.sort((a, b) => a.row - b.row || a.order - b.order);
    const assigned = wanted.map(({ row }) => Math.round(row));
    for (let i = 0; i < assigned.length; i += 1) {
      assigned[i] = Math.max(assigned[i] ?? 0, i ? (assigned[i - 1] ?? 0) + 1 : 0);
    }
    for (let i = assigned.length - 1; i >= 0; i -= 1) {
      assigned[i] = Math.min(
        assigned[i] ?? 0,
        i === assigned.length - 1 ? rows - 1 : (assigned[i + 1] ?? 0) - 1,
      );
    }
    wanted.forEach(({ id }, i) => {
      cells.set(id, { rank: index, column: 0, row: assigned[i] ?? 0 });
    });
  });

  const cellOf = (id: string): Cell => cells.get(id) ?? { rank: 0, column: 0, row: 0 };
  const firstAt = new Map<string, string>();
  for (const [id, cell] of cells) if (!cell.column) firstAt.set(`${cell.rank}:${cell.row}`, id);

  // A line leaves a part in the last column of its group straight towards the next group, unless
  // a line into another part arrives on that row. Otherwise it leaves through the gap below its
  // part. It arrives straight into a part in the first column of a group, otherwise through the
  // gap above that part.
  const plans = connections.map((connection) => {
    const source = cellOf(connection.source);
    const target = cellOf(connection.target);
    const across = firstAt.get(`${target.rank}:${source.row}`);
    const direct =
      source.column === (columns[source.rank] ?? 1) - 1 &&
      target.rank === source.rank + 1 &&
      (!across || across === connection.target);
    return { connection, source, target, direct };
  });

  // Each part that receives lines has its own lane in the gap before its group and in the gap
  // above it. Lines leave through the gap below their part, sharing one lane per receiving part,
  // or one lane per sending part where that needs fewer lanes.
  const rankLanes = new Map<number, string[]>();
  const rowLanes = new Map<number, string[]>();
  const add = (map: Map<number, string[]>, key: number, id: string) => {
    const list = map.get(key) ?? [];
    if (!list.includes(id)) map.set(key, [...list, id]);
  };
  const leaving = new Map<number, { sources: Set<string>; targets: Set<string> }>();
  for (const { connection, source, direct } of plans) {
    if (direct) continue;
    const gap = leaving.get(source.row + 1) ?? { sources: new Set(), targets: new Set() };
    gap.sources.add(connection.source);
    gap.targets.add(connection.target);
    leaving.set(source.row + 1, gap);
  }
  const exitLane = (connection: Connection, row: number) => {
    const gap = leaving.get(row + 1);
    return gap && gap.sources.size < gap.targets.size
      ? `from:${connection.source}`
      : `to:${connection.target}`;
  };
  const reach = new Map<string, number>();
  for (const { connection, source, target, direct } of plans) {
    add(rankLanes, target.rank, connection.target);
    if (!direct) add(rowLanes, source.row + 1, exitLane(connection, source.row));
    if (target.column) add(rowLanes, target.row, `to:${connection.target}`);
    reach.set(
      connection.target,
      Math.max(reach.get(connection.target) ?? 0, Math.abs(source.row - target.row)),
    );
  }
  // Long lanes lie furthest from the group, so fewer arriving lines cross them.
  for (const [rank, ids] of rankLanes) {
    rankLanes.set(
      rank,
      [...ids].sort((a, b) => (reach.get(b) ?? 0) - (reach.get(a) ?? 0)),
    );
  }

  const rowLaneIds = (gap: number) => rowLanes.get(gap) ?? [];
  const rankLaneIds = (rank: number) => rankLanes.get(rank) ?? [];
  const laneSpace = (count: number) => (count ? 2 * stub + (count - 1) * laneGap : 0);
  const gapHeight = (gap: number) => {
    const needed = laneSpace(rowLaneIds(gap).length);
    return gap === 0 || gap === rows ? needed : Math.max(rowGap, needed);
  };
  const rowTops: number[] = [];
  let y = gapHeight(0);
  for (let row = 0; row < rows; row += 1) {
    rowTops[row] = y;
    y += card.height + gapHeight(row + 1);
  }
  const gapWidth = (rank: number) => {
    const needed = rankLaneIds(rank).length ? stub + laneSpace(rankLaneIds(rank).length) : 0;
    return rank === 0 ? needed : Math.max(rankGap, needed);
  };
  const rankLefts: number[] = [];
  let x = 0;
  ranks.forEach((_rank, index) => {
    x += gapWidth(index);
    rankLefts[index] = x;
    const width = columns[index] ?? 1;
    x += width * card.width + (width - 1) * columnGap;
  });

  const left = (cell: Cell) => (rankLefts[cell.rank] ?? 0) + cell.column * (card.width + columnGap);
  const middle = (cell: Cell) => (rowTops[cell.row] ?? 0) + card.height / 2;
  // Lanes in the gap before a group start after the short stubs of lines leaving the group
  // before it.
  const laneX = (rank: number, id: string) => {
    const ids = rankLaneIds(rank);
    const gapLeft = (rankLefts[rank] ?? 0) - gapWidth(rank);
    const free = gapWidth(rank) - stub;
    return gapLeft + stub + (free - (ids.length - 1) * laneGap) / 2 + ids.indexOf(id) * laneGap;
  };
  const laneY = (gap: number, id: string) => {
    const ids = rowLaneIds(gap);
    const gapTop = gap === 0 ? 0 : (rowTops[gap - 1] ?? 0) + card.height;
    return gapTop + (gapHeight(gap) - (ids.length - 1) * laneGap) / 2 + ids.indexOf(id) * laneGap;
  };

  const positions = new Map<string, Point>();
  for (const [id, cell] of cells) positions.set(id, { x: left(cell), y: rowTops[cell.row] ?? 0 });

  const routes = new Map<string, Point[]>();
  for (const { connection, source, target, direct } of plans) {
    const start = { x: left(source) + card.width, y: middle(source) };
    const end = { x: left(target), y: middle(target) };
    const lane = laneX(target.rank, connection.target);
    const points = [start];
    if (direct) {
      points.push({ x: lane, y: start.y });
    } else {
      const out = start.x + stub;
      const below = laneY(source.row + 1, exitLane(connection, source.row));
      points.push({ x: out, y: start.y }, { x: out, y: below }, { x: lane, y: below });
    }
    if (target.column) {
      const above = laneY(target.row, `to:${connection.target}`);
      const into = end.x - stub;
      points.push({ x: lane, y: above }, { x: into, y: above }, { x: into, y: end.y });
    } else {
      points.push({ x: lane, y: end.y });
    }
    points.push(end);
    routes.set(connection.id, simplify(points));
  }
  return { positions, routes };
}

/** Drops repeated points and points in the middle of a straight stretch. */
export function simplify(points: Point[]) {
  const kept: Point[] = [];
  for (const point of points) {
    const last = kept[kept.length - 1];
    if (last && last.x === point.x && last.y === point.y) continue;
    const before = kept[kept.length - 2];
    if (
      before &&
      last &&
      ((before.x === last.x && last.x === point.x) || (before.y === last.y && last.y === point.y))
    ) {
      kept[kept.length - 1] = point;
      continue;
    }
    kept.push(point);
  }
  return kept;
}

/** An SVG path through the points with small rounded corners. */
export function roundedPath(points: Point[], radius = 6) {
  const [first, ...rest] = points;
  if (!first) return "";
  let path = `M ${first.x} ${first.y}`;
  rest.forEach((point, index) => {
    const previous = points[index] as Point;
    const next = rest[index + 1];
    if (!next) {
      path += ` L ${point.x} ${point.y}`;
      return;
    }
    const corner = Math.min(
      radius,
      Math.hypot(point.x - previous.x, point.y - previous.y) / 2,
      Math.hypot(next.x - point.x, next.y - point.y) / 2,
    );
    const towards = (to: Point) => {
      const length = Math.hypot(to.x - point.x, to.y - point.y) || 1;
      return {
        x: point.x + ((to.x - point.x) / length) * corner,
        y: point.y + ((to.y - point.y) / length) * corner,
      };
    };
    const enter = towards(previous);
    const leave = towards(next);
    path += ` L ${enter.x} ${enter.y} Q ${point.x} ${point.y} ${leave.x} ${leave.y}`;
  });
  return path;
}
