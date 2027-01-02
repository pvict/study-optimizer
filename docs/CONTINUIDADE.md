# Ritmo R1 | Guia técnico de continuidade

Este guia cobre a aplicação React + FastAPI. Leia também AGENTS.md. Para uma mudança específica, siga a rota da tela até a função de domínio e o teste correspondente. A documentação histórica em docs/ registra decisões de épocas diferentes. Se houver divergência, confira o commit em execução, a estratégia ativa do perfil, os eventos válidos do usuário e o comportamento em uma restauração.

## 1. Abrir em uma máquina nova

Use Python 3.13, Node 24 e Git. O runtime de produção está em cloud/Dockerfile. A pasta do histórico deve ficar fora do repositório. Feche qualquer servidor local anterior que escreva na mesma cópia.

```powershell
python -m venv .venv
$py = ".\.venv\Scripts\python.exe"
& $py -m pip install -r cloud/run-requirements.txt
npm.cmd --prefix web ci
npm.cmd --prefix web run build
& $py scripts/recuperar_ritmo.py ..\Historico.zip --destino ..\BaseNova
& $py scripts/ritmo_local.py ..\BaseNova --abrir
```

Para uma cópia .rr1, use o arquivo cifrado no lugar do ZIP e acrescente --chave com o caminho do arquivo de chave. A restauração verifica a estrutura, os hashes e a base antes de criar a pasta. A opção --somente-zip é para recuperar um arquivo cifrado auxiliar em um novo ZIP, sem extrair seu conteúdo. O iniciador usa apenas 127.0.0.1, escolhe uma porta disponível e permite fixá-la com --porta 8765. A consulta bloqueia gravações pela API. Para lançar dados em uma cópia descartável use --gravar. Ctrl+C encerra o servidor. Uma cópia local evolui por conta própria. Guarde o backup original imutável.

## 2. O caminho de uma ação

1. web/src/main.jsx resolve o caminho, o histórico do navegador, a barra lateral, a data, o modo de cor e os carregamentos principais. study-ui.jsx contém controles, modais, estado de recurso e tratamento das respostas. styles.css usa variáveis e regras responsivas. A marca e a fonte Manrope são servidas em /static. O Vite gera web/dist.
2. osler/run_cloud.py é o ponto de entrada do contêiner. RITMO_REACT_HOME=1 escolhe a interface React. O ramo alternativo ainda integra Streamlit em /completo. Os arquivos *_ui.py e app.py servem aos fluxos antigos. Mudar apenas esses arquivos não altera a experiência React.
3. osler/run_web.py cria o FastAPI. GET /api/today e /api/agenda resolvem a carga e o calendário. POST /api/today/publish fixa o plano elegível. /api/blocks trata o registro simples. osler/run_features.py registra os demais contratos sob /api/study, com validação de entrada, leitura, prévia e confirmação. Para listar os contratos use create_app().openapi() localmente. O Swagger público está desligado.
4. O servidor identifica a conta, valida permissões e, nas operações de gravação, JSON e X-Ritmo-Request igual a 1. Um cabeçalho de formulário sozinho não autentica. No modo local o acesso é pela máquina. Nunca exponha esse modo em uma interface de rede pública.
5. _service abre Repository e AdaptiveService. overview une o perfil, o catálogo, os registros, a agenda e o estado por tema. Os módulos funcionais calculam a proposta. A interface apresenta os dados e pede confirmação. Respostas obsoletas devem disparar nova leitura. Não reaplique automaticamente uma escrita depois de perder a conexão.
6. storage.py é o ponto de entrada para SQLite. planner_storage, planning_storage, study_agenda e os serviços específicos consultam e gravam eventos e importações. O histórico efetivo deriva dos registros ativos. Preserve a origem, a data real e os eventos substituídos. Use a API de domínio para corrigir registros.
7. Na nuvem, cloud_store.CloudWorkspace usa um diretório de trabalho temporário e cloud_postgres.SupabasePostgres para ler e sincronizar arquivos versionados. Há controle de revisão, exclusão de escritores e verificação de integridade. O disco do contêiner é efêmero. Mantenha o mecanismo de concorrência do workspace. Git, o navegador e a imagem Docker não guardam o histórico ativo.

## 3. Mapa funcional por tela

| Fluxo | Ponto de entrada | O que preservar |
|---|---|---|
| Hoje | main.jsx, study-day.jsx, hero-motion.jsx | Próximo bloco, feitos, opcionais, meta, ajustes, trocar, concluir com menos, agrupar, registrar extra e corrigir. Preservar o destino da ação após cancelar o modal. |
| Agenda | main.jsx, home_calendar, study_replanning, weekly_routine | Consulta de data, compromissos, carga, reservas, dias especiais, passado e projeção. Uma ausência de histórico não comprova falta. |
| Provas | exams.jsx, mock_exams, mock_schedule, exam_practice_service, rplus | Resultados, treino por área, simulado, correção e R+. Vínculo da prova e da prática, erros e dúvidas separados. |
| Progresso | progress.jsx, progress-dashboard.jsx, study-chart.jsx, reports.jsx | Período, volume, acerto, áreas, temas e fatos do dia. Não comparar porcentagens com denominadores ausentes. |
| Mentor | mentor-cards.jsx, coverage.jsx, coverage-categories.jsx | Recomendações explicáveis, audiência das bancas-alvo, evidência recente, lacunas e projeções. Não alterar a agenda ao expandir uma categoria. |
| Flashcards | flashcards.jsx, document-reduction.jsx, error_cards_service | Saldo desta passagem, decks, progresso, datas, importação e redução. Suspensões e reativações na plataforma externa são manuais. |
| Reagendador | rescheduler.jsx, rescheduler.py | Questões vencidas e decks, prévia única, mudanças opcionais na fila futura, itens sem vaga e confirmação transacional. |
| Ajustes e dados | settings.jsx, tools.jsx | Preferências, metas, fontes, dados externos e portabilidade. O atalho Atualizar dados abre /ajustes?aba=data. |
| Atrasos rápidos | overdue.jsx, home_overdue.py | O cartão resume até quatro pendências e inclui treino por área pendente quando existe. Consultar o Reagendador para juntar as filas. |

## 4. Catálogo, importação e procedência

- O caminho hierárquico e seu identificador distinguem temas de nomes iguais. models.normalize_path apoia a comparação. Não unir assuntos só pelo texto final. Conferir conflitos e alterações manuais em matching, matching_service, observations e observed_history.
- extraction, files, classification e storage tratam documentos, evidência e persistência. Originais e exports pertencem ao histórico junto com osler.sqlite3. Reprocessar uma versão sem perder o original. O dia de um PDF não prova que a pessoa estudou nessa data.
- planner_import, planner_snapshot, planner_service e planner_storage leem exportações manuais do Planner. Valide totais, acertos com segurança, pendências e dias sem contato. Ausência de tema numa exportação parcial não autoriza apagar histórico. Verifique a data-base da importação antes de somar práticas posteriores. Um percentual importado sem contagem exata não vira acertos inventados.
- error_cards e error_cards_service usam outra fonte, com decks e passagem próprios. Não confunda questões com cards, volume de respostas com cartões únicos ou itens pendentes de uma passagem com itens em atraso.
- incidence, guide, exam_weight_policy, exam_weight_service e exam_goals organizam incidências gerais, instituições e objetivos. Para primeiro contato, use números das instituições e depois a contagem geral. Intensidade normalizada e pesos podem aparecer nos outros cálculos. Não usar estrelas como contagem.
- Antes de automatizar uma atualização, usar somente arquivos exportados ou texto fornecido. Nunca navegar na conta do cursinho, armazenar cookies ou preencher um histórico por suposição.

## 5. Planejamento e estatística

### O que é medido

- adaptive_planning.posterior usa n questões com k acertos exatos. Observado = k/n se n positivo. Com a = k+1 e b = n−k+1, a média regularizada é a/(a+b) e o desvio é a raiz de ab/[(a+b)²(a+b+1)]. O intervalo apresentado por essa função é Wilson sobre o acerto observado. Diferencie o intervalo da média regularizada. Sem amostra, observado e intervalo ficam ausentes.
- O cálculo por modalidade mantém separados novos casos, mistos, repetidos, retornos e provas. Convicção só inclui registros com o campo informado. Para consolidar resultados compatíveis, some acertos e questões antes da divisão. A média simples dos percentuais supervaloriza blocos pequenos. Amostra acumulada, prática recente e evidência espaçada respondem a perguntas diferentes.
- classification, calibration_analysis, longitudinal, evolution_performance, progress_report e exam_coverage ajudam a interpretar intervalo, cobertura, tempo, tendência e diferenças de amostra. Registros agregados não provam o resultado de cada filho. Dados ausentes devem aparecer como desconhecidos. Uma meta é uma referência de estudo. O aplicativo não estima chance individual validada de aprovação.

### Seleção e dose

1. adaptive_service.overview constrói a visão da data. adaptive_planning calcula estados, fila, contato, evidência e recomendação. study_models e algorithm_parameters definem tipos, valores e limites. Use o perfil efetivo e o modo selecionado antes de afirmar qual intervalo vale.
2. study_allocation usa FIRST_CONTACT_QUESTIONS = 10. Um tema com menos de dez questões pode continuar na fila de primeiro contato. A elegibilidade depende também de banco, pendências, bloqueios e reservas. O desempate numérico usa incidência-alvo e geral. Uma reserva de prova pode anteceder um tema novo.
3. review_policy, balanced_reviews, topic_spacing, topic_trajectory, coverage_retention e review_queue determinam dose e próxima elegibilidade. Em coverage_v3 a evidência formal exige acerto exato, questões novas ou mistas, n de pelo menos max(8, mínimo do perfil) e separação de pelo menos max(7, parâmetro de espaçamento). A boa repetição isolada não comprova transferência.
4. O limiar favorável desse modo é max(85%, meta menos cinco pontos percentuais). Falha grave usa o intervalo de falha. Na baixa incidência sem falha grave o ramo de déficit considera pelo menos 21 dias, ou 14 em recorrência espaçada, respeitando o segundo intervalo configurado. Outras restrições e coordenadas de contato podem prevalecer.
5. Em coverage_dose, com força de incidência s a partir de 0,20, o ramo crítico busca ao menos teto(15 + 9s) e o primeiro contato incidente, teto(12 + 8s). Manutenção pode limitar a teto(8 + 4s), respeitando o mínimo. São recomendações sujeitas ao acervo e à capacidade. A data indicada não é necessariamente uma reserva.
6. grouping_service, grouped_extra e group_split tratam agregação, registro e divisão. Proteja a prática recente dos membros antes de remarcá-los em outro agrupamento. Conserve o caminho usado para consumir a cota, os totais e eventuais registros individuais. Evite contar o pai e os filhos duas vezes.
7. weekly_routine, day_goal_service, new_floor, capacity_service, final_review, daily_excess e daily_optional tratam semana, meta diária, descanso, atividades externas e extras. Um plano publicado conserva o saldo por bloco. Fazer além de um tema não deve apagar outro, encolher sua quantidade ou transferi-lo silenciosamente para os opcionais. Revalide blocos agrupados, trocas, atividades livres e mudanças de dia.

### Provas e Mentor

- mock_exams e mock_schedule guardam provas, datas, resultados e substituições. exam_practice faz rodízio de áreas e calcula reforços. O registro original, o erro, uma dúvida e a lista de reforço são entidades diferentes. Uma dúvida não reduz a nota. R+ é prática complementar, com configurações e resultado próprios. Treino por área usa o compromisso da instituição e da área. Preserve practice_id em alterações.
- O módulo de correção define teto diário de 30 e faixa padrão 8–14, com limites por banco e caminhos compactos. Confira correction_doses e schedule_corrections antes de alterar. Um tema de mais de uma prova pode compartilhar a reserva. Todas as fontes e o que já foi praticado precisam sobreviver a uma redistribuição.
- mentor_evidence observa os últimos 56 dias de blocos novos/mistos válidos. Consolida por data e tema, exclui repasses e sessões de prova. Usa até três dias dentro de 21 dias do último dado, restringindo à prática posterior ao erro quando aplicável. A referência do Mentor é a menor entre 80% e a meta da área ou do perfil. Assim uma meta aspiracional alta não mantém sozinha um tema em alerta para sempre.
- O mínimo dessa verificação é max(10, mínimo do perfil). A amostra suficiente é no mínimo 20. O resultado mais recente, quedas fortes, dias fracos e o limite superior de Wilson ajudam a distinguir oscilação de dificuldade. Melhora e recuperação são separadas. Recuperação exige também boas amostras com pelo menos sete dias de intervalo. Ver mentor.py, attention_priority, exam_error_evidence e home_priorities para a ordem e a exposição na interface.
- Cobertura observada, categoria ampla, subtema, incidência ponderada e previsão futura precisam de legendas e denominadores distintos. Uma projeção não gera histórico. Reabra a evidência de um tema após novo registro, correção ou cancelamento.

## 6. Reagendador

Entre em Ferramentas → Reagendador. Selecione os temas atrasados, a fila de flashcards ou as sessões sem registro. Em Critérios e preferências, escolha quando iniciar as questões e se permite mover as reservas futuras de cards. Ver prévia mostra o antes e o depois, com a fila detalhada recolhida. Voltar descarta a proposta na interface. Confirmar reagendamento salva o que encontrou vaga. Itens sem vaga continuam pendentes.

### Simulados e treinos sem registro

- O cartão de atrasos em Hoje inclui uma ocorrência de cada tipo antes de preencher as outras vagas. A ausência de lançamento pede verificação. Se já fez a atividade, registre o resultado em Provas. A seção Como a meta foi definida explica a divisão entre questões do plano e treino por área. Revisões externas ficam separadas.
- training_recovery.pending_sessions consulta séries ativas e resultados. Treinos por área usam o ID do compromisso e mantêm a instituição e a área. Um treino já previsto para hoje só sai se for selecionado expressamente e houver vaga confirmada. Simulados usam a data da ocorrência reservada e o registro de prova completa naquele dia. Ocorrências canceladas ou bloqueadas não geram pendências de simulado. Simulados requerem um dia sem reservas conflitantes e intervalo mínimo de três dias entre provas simuladas.
- O R+ usa o último treino publicado em cada data e a projeção registrada no plano diário para a semana atual e a seguinte. Não se reconstrói um passado só por dias preferenciais. Uma dispensa intencional ou o resultado do tema encerram o aviso. Um R+ atrasado só ocupa automaticamente uma vaga sem candidato regular. Para trocar a sessão regular, a prévia identifica a substituição antes de confirmar. A prévia permite reservar dentro das vagas das próximas 12 semanas sem aumentar a frequência. Isso não gera um resultado de estudo.
- A seleção trainings de /api/study/rescheduler/preview é opcional. training.recover guarda as ocorrências, a origem e as datas anteriores. StudyAgenda e RPlusService projetam os eventos na agenda. Ao combinar sessões e listas, a prévia considera a nova ocupação antes de distribuir questões e cards. Não deduzir execução de uma proposta. Conferir tests/test_training_recovery.py e tests/test_run_web.py.

### Proteção do dia e atrasos

- O plano monta primeiro as reservas da data e a distribuição normal. published_misses identifica saldos publicados mesmo sem reserva. allocate_day separa atrasos da seleção de novos e revisões e só aceita um saldo inteiro quando sobram questões e vaga de tema. O calendário consome o saldo projetado uma vez. Não confundir uma data de revisão estatística com uma obrigação publicada.
- A captura de hoje protege o plano. Treinos por área vencidos ficam aguardando confirmação no Reagendador, preservando os já publicados. Os cards mantêm os decks reservados. Na fila livre, os atrasados só entram se o deck couber após os regulares.
- O botão + Hoje abre uma confirmação independente da seleção de redistribuição. POST /api/study/rescheduler/today valida dia, token e saldo no servidor. Usa uma lista extra acima da meta sem alterar a configuração da rotina. Um tema já no dia não pode ser incluído novamente por esse atalho.
- Uma substituição explicitamente autorizada da captura inicial pode usar replaces_daily_anchor com o ID anterior. Preservar a captura anterior no histórico. Não aplicar automaticamente em dias futuros.

### Cálculo

- GET /api/study/rescheduler separa temas sem nova data dos que já voltaram hoje. Só o primeiro grupo começa selecionado. A última proposta publicada de cada dia com independent_blocks comprova o compromisso inclusive no primeiro contato. collect_backlog desconta o estudo do próprio tema, ignora extras livres, evita somar faltas sucessivas e preserva o saldo publicado. Datas futuras e dispensas continuam protegidas. Um tema sem prática no catálogo, por si só, não gera atraso.
- A prévia identifica os blocos que sairão de hoje. Na confirmação, home_overdue.move_today guarda somente os IDs selecionados que receberam data. A proposta original continua protegendo os outros blocos. published_recovery mantém a reserva de primeiro contato e permite concluir saldos menores que o bloco mínimo. O aviso de Hoje informa quantas pendências já têm vaga no dia.
- Para uma revisão comum em collect_backlog, o risco é (1 + dias de atraso / intervalo) × (1 + força de incidência), com fator dois por baixo acerto e outro fator dois por pendência de retorno. O resumo prioriza reforços e urgências, usa risco limitado a 5 para ordenação e desempata por vencimento mais recente e caminho. Linhas de outras origens podem vir com risco próprio.
- POST /api/study/rescheduler/preview valida seleção, dia e token. Os IDs devem existir na lista do servidor. A primeira data permitida é amanhã ou o começo da preparação, o que for posterior. study_replanning.preview_replan usa modo balanced sem acréscimo, janela de até 90 dias e limite do perfil. Abate ocupação, dias bloqueados, compromissos e reservas existentes. Testa vagas por quantidade, tipo da cota e número de temas. O atraso conserva data de origem, erro ou dúvida e vínculos de prova.
- card_rescheduling.propose considera a passagem ativa, o que já está previsto hoje e os próximos 28 dias, com deck inteiro e capacidade calculada por error_cards_service. Com pelo menos cinco respostas no último registro com recordação, fragilidade = 1 − lembradas/(cobertas + repetições). Prioridade = pontuação × (1 + 0,25 × fragilidade) × (1 + min(28, atraso em dias)/112). O padrão separa vagas de reservas existentes e coloca atrasados à frente dos demais livres. Desmarcar a preservação permite redistribuir a fila futura por pontuação. O saldo não acomodado continua na fila.
- A prévia inclui a fila futura de cards, inclusive outros decks que preenchem a capacidade. O número de pendências com data conta itens e não o número de questões ou cartões. Aumentar a meta e reorganizar atrasos são ações distintas. Não criar uma rotina de retomada limitante ao confirmar.
- POST /api/study/rescheduler/apply recebe somente o identificador da prévia. A memória do processo guarda a proposta por até 900 segundos com limite de armazenamento. Reinício, troca de instância, virada do dia, alteração do plano ou confirmação duplicada podem exigir nova prévia. Aplique com a mesma data e token. StudyAgenda.append usa BEGIN IMMEDIATE e confere o token novamente, escrevendo reschedule.apply e/ou error_cards.reschedule na mesma transação. Uma falha não deve deixar meia operação. Uma escrita local não substitui a confirmação de sincronização na nuvem.

## 7. Testes, implantação e retorno

- Instale as dependências de cloud/run-requirements.txt e dos testes (pytest, httpx e requirements-dev.txt). Antes de alterar, registre git status, a revisão remota, o backup e seus hashes. Faça uma restauração de ensaio fora da pasta de produção. Execute python -m pytest -q tests/test_run_web.py e depois python -m pytest -q. Instale o Chromium do Playwright quando os testes de interface exigirem. Compile novamente o React após mudar JSX ou CSS.
- Casos mínimos de regressão do Reagendador incluem uma fila de cada vez, as duas juntas, descanso, simulado, data da prova, capacidade esgotada, deck que não cabe, cancelamento, reserva anterior, token antigo, virada do dia e confirmação repetida. Compare o plano atual, saldo, sessões e eventos antes e depois. Teste o mesmo celular e desktop com temas claro e escuro e identifique foco de teclado, zoom, overflow e leitura dos avisos.
- Para planejar alterações em geral, simule listas extras, acertos acima da meta, menos questões que o solicitado, grupos e filhos, resultado corrigido, importação repetida e uma reserva já cumprida. Confirme que áreas, novos e R+ não foram misturados. Nunca use registros fictícios na conta real.
- Para publicar, use scripts/cloud_run_source.py com um destino inexistente e --revision apontando para o commit testado. O script constrói uma lista permitida a partir do Git. Não envie a pasta de trabalho nem a de continuidade para o build. No Cloud Run use o serviço, região, conta de build e segredos já configurados. Crie uma revisão sem tráfego. Verifique que a revisão ficou pronta, que IAP está ligado, que o dono tem acesso e que o diretório de dados não entrou na imagem. Então transfira tráfego e teste autenticado.
- Variáveis relevantes são RITMO_REACT_HOME, RITMO_IAP_AUDIENCE, RITMO_OWNER_EMAIL, RITMO_STORAGE_SECRET (caminho montado para o TOML com seção cloud) e RITMO_ENABLE_WRITES. RITMO_LOCAL_DATA vale para ambiente local sem K_SERVICE. Não registre valores secretos. Nunca desative o IAP para facilitar uma verificação. O acesso anônimo redirecionado não prova a renderização autenticada.
- Se houver regressão, reverta o tráfego para a revisão anterior pronta, preserve os dados e investigue a compatibilidade da versão com o esquema. Reverter o código não desfaz os estudos. Antes de restaurar dados, baixe a versão mais recente em /api/study/backup e valide as duas cópias. Restaurar um histórico antigo pode descartar lançamentos posteriores. Prefira recuperar só o evento necessário por correção na interface.
- Em caso de divergência entre máquinas, não mescle bancos por concatenação. Escolha a cópia canônica, confira os lançamentos posteriores e registre diferenças uma única vez. Para manter a continuidade, renove os backups após mudanças e guarde as chaves separadamente do material cifrado.
