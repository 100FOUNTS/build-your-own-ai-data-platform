import { readFileSync } from 'node:fs';
import { c4 } from '@mermaid-js/diagram-c4';

for (const path of process.argv.slice(2)) {
  try {
    const source = readFileSync(path, 'utf8');
    const { model, diagnostics } = c4.parse(source, { config: {} });
    const errors = diagnostics.filter(({ severity }) => severity === 'error');
    if (errors.length) throw new Error(errors.map(({ message }) => message).join(' '));
    const kind = model?.c4Type;
    if (kind !== 'C4Context' && kind !== 'C4Container') {
      throw new Error('Expected C4Context or C4Container.');
    }
    const parentAlias = (index) => model.boundaries[index]?.alias ?? null;
    const shapes = model.elements.map(
      ({ alias, kind: type, parent }) => ({ alias, type, parentBoundary: parentAlias(parent) }),
    );
    const boundaries = model.boundaries.map(
      ({ alias, type, parent }) => ({ alias, type, parentBoundary: parentAlias(parent) }),
    );
    const relations = model.relations.map(({ from, to }) => ({ from, to }));
    console.log(JSON.stringify({ kind, shapes, boundaries, relations }));
  } catch (error) {
    console.error(`${path}: ${error.message}`);
    process.exitCode = 1;
  }
}
