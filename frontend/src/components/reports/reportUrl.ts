import type { QueryCondition, RegistryField, RegistryResponse } from '../../types';

export class URLParamError extends Error {
  constructor(message: string) {
    super(message);

    this.name = 'URLParamError';
  }
}

export const valueIsEmpty = (value: QueryCondition['value']) => {
  if (
    value === undefined ||
    value === null ||
    (typeof value === 'string' && value.trim() === '') ||
    (Array.isArray(value) && value.length === 0)
  )
    return true;
  return false;
};

export const isCompleteCondition = (
  condition: QueryCondition | undefined,
  operation: RegistryField['operations'][number] | undefined
) => {
  if (!condition || !operation) return false;
  if (operation.value_kind !== 'none' && valueIsEmpty(condition.value)) return false;
  return true;
};

export const convertParamToValue = (
  valueKind: RegistryField['operations'][number]['value_kind'],
  param: string
): string | number | boolean | string[] | undefined => {
  switch (valueKind) {
    case 'number':
      if (param.trim() === '') throw new URLParamError('Must not be an empty string');
      if (!Number.isNaN(Number(param))) return Number(param);
      else throw new URLParamError('Must be a parsable as a number');
    case 'boolean':
      if (['true', 'false'].includes(param)) return param === 'true';
      else throw new URLParamError('Must be either true or false');
    case 'choices':
      if (param.split(',').filter(Boolean).length > 0) return param.split(',').filter(Boolean);
      else throw new URLParamError('Must contain at least one choice');
    case 'none':
      return undefined;
    case 'date':
    case 'choice':
    case 'text':
    case 'location':
      return param.trim();
  }
};

export const definitionToParam = (conditions: QueryCondition[]) => {
  const params = new URLSearchParams();
  for (const condition of conditions) {
    const key = `${condition.field}__${condition.op}`;
    const value = condition.value;

    switch (typeof value) {
      case 'string':
        params.append(key, value.trim());
        break;
      case 'number':
        params.append(key, String(value));
        break;
      case 'boolean':
        params.append(key, value.toString());
        break;
      case 'undefined':
        params.append(key, 'true');
        break;
      case 'object':
        if (Array.isArray(value)) {
          params.append(key, value.join(','));
        } else if (value === null) {
          params.append(key, 'true');
        }
        break;
      case 'bigint':
      case 'symbol':
      case 'function':
        throw new URLParamError(`Invalid value: ${value} passed for ${condition.field}`);
    }
  }

  return params;
};

export const paramToDefinition = (
  searchParams: URLSearchParams,
  rField: RegistryResponse[number]
): QueryCondition | undefined => {
  const params = Array.from(searchParams.entries());
  const matchedParam = params.find(([fieldOp, _]) => fieldOp.split('__')[0] === rField.key);

  if (matchedParam) {
    const [fieldOp, value] = matchedParam;
    const [field, op] = fieldOp.split('__');
    const operation = rField.operations.find((o) => o.key === op);
    if (operation) {
      const condition: QueryCondition = {
        field: field,
        op: op,
      };
      if (operation.value_kind !== 'none') {
        try {
          condition.value = convertParamToValue(operation.value_kind, value);
        } catch (error) {
          if (error instanceof URLParamError) {
            throw new URLParamError(
              `Invalid value ${value} provided for ${rField.label}: ${error.message}`
            );
          } else {
            throw new Error('An unknown error occurred', { cause: error });
          }
        }
      }
      return condition;
    } else throw new URLParamError(`Found invalid operator ${op} for ${field}`);
  }
};
