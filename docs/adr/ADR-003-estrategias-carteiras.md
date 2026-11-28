ADR-003 — Estratégias e simulação das cinco carteiras
- Status: Aprovado
- Data: 28/11/2026
- Requisito relacionado: RF-09
- Tarefa relacionada: T-13
- Escopo inicial de validação: coleção MEG (group_id=24380)
1. Contexto
O projeto deve comparar cinco estratégias com capital inicial de R$ 1.000,00, avaliadas diariamente pelo valor de liquidação. A simulação deve utilizar apenas informações disponíveis na data de cada decisão, comprar unidades inteiras, preservar caixa residual e permitir configurar a taxa de venda.

A primeira data com preços disponíveis para MEG é 17/11/2026. O histórico atualmente disponível para essa coleção contém observações de preços em 17/11, 18/11 e 23/11/2026. A simulação deve respeitar essas datas observadas e não criar preços ou retornos artificiais.
2. Premissas comuns
1. Cada carteira começa com R$ 1.000,00 em caixa na primeira data elegível.
2. A composição inicial é definida exclusivamente com informações disponíveis na primeira data da simulação.
3. Compras são feitas em unidades inteiras. Não há compra fracionária.
4. O valor não utilizado nas compras permanece em caixa em reais.
5. O caixa residual é remunerado pelo CDI diário quando houver observação CDI para a data. Em datas sem observação CDI, a taxa aplicada é zero; não se cria observação.
6. Não há rebalanceamento automático nem compras adicionais após a montagem inicial. As posições são mantidas até o fim do período.
7. Para compra de ativos cotados em USD, converter o preço para BRL pela PTAX de venda aplicável à data da operação.
8. Para avaliar a liquidação de ativos cotados em USD, converter o preço para BRL pela PTAX de compra aplicável à data de avaliação.
9. A PTAX utilizada nunca pode ser posterior à data da operação ou avaliação. Na falta de uma cotação na data, utiliza-se a última PTAX de fechamento anterior ou coincidente.
10. A taxa de venda padrão é 15%, como parâmetro configurável. A taxa incide sobre o valor bruto de liquidação de cartas e produtos selados, não sobre o caixa em reais nem sobre a carteira em dólar.
11. Os preços de mercado ausentes em uma data de avaliação podem ser carregados da última observação anterior disponível para aquele ativo. A data original do preço deve ser registrada; nunca se usa preço futuro.
12. A ausência de preço na data inicial de seleção impede a escolha daquele ativo nessa data. Não se antecipa informação de datas posteriores.
13. Os resultados são reconstruíveis a partir da Gold e devem ser idempotentes.
3. Estratégias
3.1. selado
- Ativo-alvo: produto Mega Evolution Booster Box, product_id=644298, da coleção MEG.
- Na primeira data, comprar o máximo de unidades inteiras que o capital permitir, usando o preço em USD convertido pela PTAX de venda.
- Se o ativo-alvo não tiver preço disponível na data inicial, selecionar como fallback o produto selado de maior market_price entre os produtos com preço disponível naquela data.
- O fallback só é acionado pela ausência de preço do ativo-alvo, não pelo fato de o preço superar o capital disponível.
- Se nenhuma unidade inteira puder ser comprada, o capital permanece em caixa e rende CDI.
3.2. cesta_raras
- Na primeira data, selecionar as dez cartas físicas de maior market_price entre as raridades elegíveis: Double Rare, Hyper Rare, Illustration Rare, Mega Attack Rare, Mega Hyper Rare, Special Illustration Rare, Ultra Rare e Black White Rare.
- Code Card é excluído por não representar uma carta física da coleção.
- Cada carta é identificada por group_id e product_id; não se conta o mesmo produto mais de uma vez por possuir vários acabamentos.
- Para a seleção inicial, quando houver mais de um acabamento para o mesmo produto, utilizar a variante de maior market_price na data inicial. Empates são resolvidos pelo nome do acabamento em ordem alfabética.
- Reservar R$ 100,00 de orçamento para cada uma das dez cartas selecionadas.
- Comprar floor(orçamento_da_carta / preço_unitário_em_BRL) unidades inteiras de cada carta. O saldo não utilizado de cada reserva permanece no caixa comum da carteira.
3.3. propria
Estratégia própria aprovada pelo aluno: cesta diversificada de cinco cartas raras físicas acessíveis.
- Na primeira data, considerar as raridades elegíveis da estratégia cesta_raras, excluindo Code Card.
- Para cada produto, quando houver mais de um acabamento, escolher a variante de maior market_price na data inicial. Empates são resolvidos pelo nome do acabamento em ordem alfabética.
- Converter o preço unitário para BRL pela PTAX de venda da primeira data.
- Considerar apenas cartas cujo preço unitário em BRL seja menor ou igual a R$ 200,00.
- Selecionar as cinco cartas de maior market_price entre as elegíveis, sem duplicar product_id.
- Reservar R$ 200,00 para cada carta selecionada.
- Comprar floor(200,00 / preço_unitário_em_BRL) unidades inteiras de cada carta. O saldo não utilizado permanece no caixa comum da carteira.
- Se houver menos de cinco cartas elegíveis, alocar apenas nas disponíveis; o restante permanece em caixa.
3.4. dolar
- Converter os R$ 1.000,00 iniciais para USD pela PTAX de venda da primeira data.
- Manter o saldo integral em USD durante o período, sem negociação de outros ativos.
- Avaliar diariamente o saldo em BRL pela PTAX de compra aplicável à data.
- Não aplicar taxa de venda de marketplace à posição em dólar.
3.5. cdi
- Aplicar o capital inicial integralmente ao CDI.
- A taxa diária é obtida de fato_cambio_diario.taxa_cdi_dia, armazenada como percentual; converter para fator dividindo por 100.
- Capitalizar em juros compostos nas datas em que possui_observacao_cdi=true.
- Nas datas sem observação CDI, aplicar taxa zero, sem inventar taxa.
4. Avaliação diária e liquidação
Para cada ativo em USD, o valor bruto em reais na data de avaliação é:

quantidade × último_market_price_usd_observado × PTAX_compra_aplicável

O valor líquido de liquidação de cartas e selados é:

valor_bruto_BRL × (1 - taxa_venda)

O patrimônio líquido diário da carteira é:

caixa_BRL_corrigido_pelo_CDI + soma_dos_valores_líquidos_de_liquidação_das_posições

O valor da carteira em dólar é:

saldo_USD × PTAX_compra_aplicável

O valor da carteira CDI é o saldo acumulado com capitalização diária nos dias com observação CDI.

A taxa de venda é uma hipótese de liquidação para comparação entre estratégias. Ela não é debitada diariamente do caixa nem reaplicada sobre o preço de compra.
5. Métricas
- Patrimônio líquido diário em BRL.
- Retorno acumulado: valor_liquido_diario / capital_inicial - 1.
- Retorno acumulado do CDI como benchmark.
- Excesso de retorno sobre CDI em pontos percentuais.
- Drawdown diário e drawdown máximo.
- Caixa residual diário.
- Quantidade e identificação dos ativos comprados.
- Data do preço de mercado carregado e data da PTAX aplicada.
- Taxa de venda aplicada.
6. Rastreabilidade e idempotência
Cada execução deve preservar a composição inicial, o preço utilizado, o câmbio aplicado, as quantidades inteiras, o caixa residual e os parâmetros. A reconstrução integral não pode duplicar linhas nem alterar a seleção inicial em função de dados futuros.

A implementação deve gerar, no mínimo, uma série diária por carteira e uma tabela de posições/movimentações iniciais. A publicação será feita no caminho definido pelo contrato comum da turma, após validação local.
7. Critérios de validação
- Cada carteira começa exatamente com R$ 1.000,00.
- Quantidades compradas são inteiras e não negativas.
- Nenhuma compra ultrapassa o orçamento disponível.
- Os saldos de caixa nunca ficam negativos.
- A seleção inicial usa somente preços da primeira data.
- O fallback de selado só ocorre se o Booster Box não tiver preço inicial.
- Um produto não aparece duplicado na seleção por causa de acabamentos diferentes.
- A PTAX aplicada é de data menor ou igual à data da operação/avaliação.
- A taxa de venda incide somente sobre a liquidação de cartas e selados.
- Caixa residual e carteira CDI são capitalizados somente com observações CDI válidas.
- Preços carregados são sempre da última observação anterior ou coincidente.
- A execução repetida com as mesmas entradas e parâmetros produz os mesmos resultados, sem duplicidade.