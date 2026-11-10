import { useQuery } from "@tanstack/react-query"
import { reportKeys } from "../../api/queryKeys"
import { getReportsRegistry } from "../../api/reports"
import { Box, Container, List, ListItem } from "@mui/material"
import { PageHeader } from "../shared/PageHeader"

export const Reports = () => {

    const {
        data: reports,
        isPending,
        isError,
        error
    } = useQuery({
        queryKey: reportKeys.fields(),
        queryFn: () => getReportsRegistry()
    })

    return (
        <Container maxWidth={false}>
            <PageHeader
                title="Reports"
                subtitle="Generate and manage reports."
            />
            <Box>
                {isError && (
                    <>{error}</>
                )}
                <List>
                    {!isPending && reports && reports.map(report => (
                        <ListItem>
                            {report.label}: {report. type}
                        </ListItem>
                    ))}
                </List>
            </Box>
        </Container>
    )
}