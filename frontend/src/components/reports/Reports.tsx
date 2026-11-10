import { useQuery } from '@tanstack/react-query';
import { reportKeys } from '../../api/queryKeys';
import { getFields } from '../../api/reports';
import { Box, Container, List, ListItem } from '@mui/material';
import { PageHeader } from '../shared/PageHeader';

export const Reports = () => {
  const {
    data: fields,
    isPending,
    isError,
    error,
  } = useQuery({
    queryKey: reportKeys.fields(),
    queryFn: getFields,
  });

  return (
    <Container maxWidth={false}>
      <PageHeader title="Reports" subtitle="Generate and manage reports." />
      <Box>
        {isError && <>{error}</>}
        <List>
          {!isPending &&
            fields &&
            fields.map((field) => (
              <ListItem key={field.key}>
                {field.label}: {field.type}
              </ListItem>
            ))}
        </List>
      </Box>
    </Container>
  );
};
