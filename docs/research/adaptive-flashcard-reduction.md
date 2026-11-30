# Gerenciador adaptativo de carga e suspensões de flashcards

A seção Flashcards → Reduzir outras revisões tem acesso direto pelo Mentor. Não automatiza a Osler, não altera a agenda de questões, não cancela sessões e não estima redução de revisões pelo número de cartões estudados.

## Carga

O usuário informa média e, opcionalmente, pico da previsão da plataforma (7/30/60 dias), limite total de respostas, cards próprios fora da previsão e a amostra de respostas que geraram retornos no dia seguinte. Não conte os cards pessoais duas vezes.

Com T = limite total e p = fração registrada de retornos, a referência conservadora de equilíbrio é floor(T × (1 − p)); a diferença é a reserva. Sem amostra usa-se 30% como cenário provisório explícito, não como medição. A aproximação supõe retornos recorrentes com fração estável; não modela o agendador da Osler nem prevê retenção. Picos e carga média são comparados separadamente. Previsões do mesmo horizonte são comparadas descritivamente, sem atribuir a variação causalmente à suspensão.

## Evidência e decisões

- Proteção: erros de provas/treinos recentes ou pendentes de reforço, dificuldade, erros críticos/recorrentes, novas criações, risco explícito, convicção baixa, acerto insuficiente, e urgência. O período de 30 dias para erros de provas é uma proteção operacional; o reforço pendente continua protegido independentemente desse período.
- Domínio consistente: para baixa incidência, pelo menos 30 questões inéditas com contagens exatas, em dois dias, acerto ≥85% e limite inferior do intervalo de Wilson ≥75%. Para maior incidência/prioridade elevada, exige pelo menos 50 inéditas, 90% de acertos, limite inferior ≥80%, dois dias, convicção medida em pelo menos 30 questões e ≥85%, e contato recente. Nunca recomendar deck inteiro nem High Yield automaticamente.
- Facilidade provável: evidência indireta ou histórico favorável; uma pausa seletiva experimental por 7 dias só é elegível com incidência baixa, ≥20 questões distintas e convicção histórica ≥80% e sem sinais contrários. Nos demais casos, confirmar nas próximas listas previstas. O PDF isolado não comprova domínio; percentuais de convicção não são acerto.
- Domínio parcial ou desconhecido: manter revisão dos conceitos essenciais; não autorizar uma pausa baseada em ausência de informação.
- Acompanhamento: reativar seletivamente se houver deterioração, dificuldade ou erro recente. Ao chegar ao prazo, confirmar retenção; prolongar por 21 dias somente quando houver ≥30 inéditas em dois dias após a pausa, acerto ≥90% e limite inferior ≥75%, sem sinais contrários e mantendo a elegibilidade atual. Registros aditivos preservam a pausa anterior, reativação manual e prorrogação.

As decisões podem ser registradas localmente apenas pelo usuário. O app não conhece quais cartões individuais são High Yield, não afirma que 16 cards suspensos poupam 16 revisões diárias e não altera a quantidade de blocos.

## Evidência científica

Rawson e Dunlosky (2011), [Optimizing schedules of retrieval practice for durable and efficient learning](https://pubmed.ncbi.nlm.nih.gov/21707204/), mostram que recuperação e reaprendizagem espaçadas promovem retenção com economia de prática. Karpicke e Bauernschmidt (2011), [Spaced retrieval](https://pubmed.ncbi.nlm.nih.gov/21574747/), sustentam que espaçamento é importante, não que um intervalo específico seja universal. Deng et al. (2015), [Student-directed retrieval practice](https://pubmed.ncbi.nlm.nih.gov/26498443/), observaram associação de questões e flashcards com desempenho, sem demonstrar causalidade ou o limite ideal.

Os limiares, períodos de 7/21 dias e margem de retorno são heurísticas transparentes e conservadoras, não resultados diretamente prescritos por esses estudos. Valide por desempenho subsequente e carga observada.
