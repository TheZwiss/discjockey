// One declared value per type shape isPayloadType is asked about (the test reads their types).
import type { Kind, Page, Res, Row } from './bridge/types';

type Local = { id: number };

export declare const aRow: Row;
export declare const aRows: Row[];
export declare const aTuple: [Row, Row];
export declare const aPromise: Promise<Row>;
export declare const aPartial: Partial<Row>;
export declare const aPick: Pick<Row, 'id' | 'name'>;
export declare const aNullable: Row | null;
export declare const aKind: Kind;
export declare const aKindOrNull: Kind | null;
export declare const aRes: Res<Page>;
export declare const aMixed: Row | string;
export declare const aString: string;
export declare const aNumbers: number[];
export declare const aLocal: Local;
export declare const aRecord: Record<string, Row>;
