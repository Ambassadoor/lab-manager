import { apiFetch } from './client';
import type { RegistryResponse, QueryRequest, ContainerReport } from '../types';

export const getFields = (): Promise<RegistryResponse> => {
  return apiFetch('/api/reports/fields/');
};

export const runReport = (query: QueryRequest): Promise<ContainerReport[]> => {
  return apiFetch(`/api/reports/query/`, {
    method: 'POST',
    body: JSON.stringify(query),
  });
};
