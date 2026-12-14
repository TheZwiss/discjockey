export const CONTRACT_METHODS = ['peek', 'save', 'start', 'stop'] as const;
export type ContractMethod = (typeof CONTRACT_METHODS)[number];
export const WRITE_METHODS = ['save', 'start', 'stop'] as const satisfies readonly ContractMethod[];
