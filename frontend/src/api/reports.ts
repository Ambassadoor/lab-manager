import { apiFetch} from "./client";
import type {
RegistryResponse, QueryRequest,
Container
} from '../types'

export const getReportsRegistry = (): Promise<RegistryResponse[] | []> => {
    return apiFetch('/api/reports/fields/')
}

export const createReport = (query: QueryRequest): Promise<Container[] | []> => {
    return apiFetch(`/api/reports/query/`, {
        method: 'POST',
        body: JSON.stringify(query)
    })
}