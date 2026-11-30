import { IconButton, InputAdornment, MenuItem, Select, TextField } from '@mui/material';
import type { QueryCondition, RegistryField, RegistryResponse } from '../../types';
import { Clear } from '@mui/icons-material';

type Operation = RegistryResponse[number]['operations'][number];

type reportInputParams = {
  operation: Operation;
  field: RegistryField;
  value: QueryCondition['value'];
  onChange: (value: QueryCondition['value']) => void;
};

export const ReportInput = ({ operation, field, value, onChange }: reportInputParams) => {
  const handleClear = () => {
    onChange(undefined);
  };

  switch (operation.value_kind) {
    case 'text':
    case 'number':
    case 'date':
      return (
        <TextField
          value={value ?? ''}
          onChange={(e) => onChange(e.target.value)}
          type={operation.value_kind}
          variant="outlined"
          slotProps={{
            input: {
              endAdornment: value !== undefined && value !== null && value !== '' && (
                <InputAdornment position="end">
                  <IconButton onClick={handleClear} edge="end" size="small">
                    <Clear fontSize="small" />
                  </IconButton>
                </InputAdornment>
              ),
            },
          }}
        ></TextField>
      );
    case 'boolean':
      return (
        <Select value={value ?? ''} onChange={(e) => onChange(e.target.value)}>
          <MenuItem value="true">True</MenuItem>
          <MenuItem value="false">False</MenuItem>
        </Select>
      );
    case 'choice':
      return (
        <Select
          value={typeof value === 'string' ? value : ''}
          onChange={(e) => onChange(e.target.value)}
        >
          {field.choices &&
            field.choices.map((c, i) => (
              <MenuItem key={i} value={c.value}>
                {c.label}
              </MenuItem>
            ))}
        </Select>
      );
    case 'choices':
      return (
        <Select
          value={Array.isArray(value) ? value : typeof value === 'string' ? [value.toString()] : []}
          multiple
          onChange={(e) => onChange(e.target.value)}
        >
          {field.choices &&
            field.choices.map((c, i) => (
              <MenuItem key={i} value={c.value}>
                {c.label}
              </MenuItem>
            ))}
        </Select>
      );
    case 'none':
      return null;
  }
};
