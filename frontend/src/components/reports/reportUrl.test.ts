import { describe, expect, it } from 'vitest';
import { paramToDefinition, definitionToParam, URLParamError } from './reportUrl';
import type { QueryCondition, RegistryField } from '../../types';

const nameField: RegistryField = {
  key: 'name',
  label: 'Name',
  type: 'text',
  operations: [{ key: 'contains', label: 'Contains', value_kind: 'text' }],
  choices: [],
};

const tareWeightField: RegistryField = {
  key: 'tare_weight',
  label: 'Tare Weight',
  type: 'number',
  operations: [{ key: 'gt', label: '>', value_kind: 'number' }],
  choices: [],
};

const dateReceivedField: RegistryField = {
  key: 'date_received',
  label: 'Date Received',
  type: 'date',
  operations: [
    { key: 'is_empty', label: 'Is Blank', value_kind: 'none' },
    { key: 'older_than_days', label: 'More than ... days ago', value_kind: 'number' },
    { key: 'before', label: 'Before', value_kind: 'date' },
  ],
  choices: [],
};

const unitField: RegistryField = {
  key: 'unit',
  label: 'Unit',
  type: 'choice',
  operations: [{ key: 'is_any_of', label: 'Is any of', value_kind: 'choices' }],
  choices: [],
};

describe('paramValues', () => {
  it.each([
    { field: nameField, condition: { field: 'name', op: 'contains', value: 'fisher' } },
    { field: tareWeightField, condition: { field: 'tare_weight', op: 'gt', value: 0 } },
    { field: dateReceivedField, condition: { field: 'date_received', op: 'is_empty' } },
    {
      field: dateReceivedField,
      condition: { field: 'date_received', op: 'older_than_days', value: 10 },
    },
    {
      field: dateReceivedField,
      condition: { field: 'date_received', op: 'before', value: '2026-11-29' },
    },
    { field: nameField, condition: { field: 'name', op: 'contains', value: '&' } },
    { field: nameField, condition: { field: 'name', op: 'contains', value: '=' } },
    { field: unitField, condition: { field: 'unit', op: 'is_any_of', value: ['mg', 'g'] } },
    { field: unitField, condition: { field: 'unit', op: 'is_any_of', value: ['g'] } },
  ] as const)('$condition.field $condition.op', (data) => {
    expect(
      paramToDefinition(definitionToParam([data.condition as QueryCondition]), data.field)
    ).toEqual(data.condition);
  });

  it.each([
    { field: tareWeightField, condition: { field: 'tare_weight', op: 'gt', value: 'abc' } },
    { field: unitField, condition: { field: 'unit', op: 'is_any_of', value: [] } },
    { field: tareWeightField, condition: { field: 'tare_weight', op: 'gt', value: '' } },
  ] as const)(`throws a URLParamError for $condition.value passed to $field.label`, (data) => {
    expect(() =>
      paramToDefinition(definitionToParam([data.condition as QueryCondition]), data.field)
    ).toThrow(URLParamError);
  });
});
