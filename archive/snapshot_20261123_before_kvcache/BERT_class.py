import os
import tensorflow as tf
from transformers import BertTokenizer, TFBertForSequenceClassification
import numpy as np

class BertClassification:
    def __init__(self, model_path='./bert_base_model', label_map='./label_map.txt'):
        # 加載分詞器和已保存的模型
        self.tokenizer = BertTokenizer.from_pretrained(model_path)
        self.model = TFBertForSequenceClassification.from_pretrained(model_path)

        # 讀取label_map
        self.label_map = {}
        self.label_index = {}
        with open(label_map, 'r', encoding='utf-8') as f:
            for line in f:
                label, class_index, class_name = line.strip().split('\t')
                self.label_map[int(label)] = class_name
                self.label_index[int(label)] = class_index

    # 定義預測函數
    def predict(self, texts, threshold=0.5):
        encodings = self.tokenizer(texts, truncation=True, padding=True, max_length=128, return_tensors='tf')
        inputs = {'input_ids': encodings['input_ids'], 'attention_mask': encodings['attention_mask']}
        outputs = self.model(inputs)
        probabilities = tf.nn.softmax(outputs.logits, axis=-1).numpy()
        predictions = []

        for i, probs in enumerate(probabilities):
            max_prob = np.max(probs)
            if max_prob < threshold:
                predictions.append(self.label_map[0])
                predicted_label = 0
            else:
                predicted_label = np.argmax(probs)
                predictions.append(self.label_map[predicted_label])

        return predicted_label, predictions

if __name__ == "__main__":
    model_path = "./BERT_Models/1118_custom_model"
    label_map = f"{model_path}/label_map.txt"
    classifier = BertClassification(model_path=model_path, label_map=label_map)

    # 測試文本
    test_texts = ['調高音量', '調低音量', '關閉音量', '風量增大', '天氣不好', '調高溫度']
    label, predictions = classifier.predict(test_texts, threshold=0.8)

    # 輸出結果
    results = list(zip(test_texts, predictions))  # 使用`predictions`列表
    print(results)

    while True:
        test_texts = input('請輸入測試文本:')
        label, predictions = classifier.predict([test_texts], threshold=0.8)
        print(label, predictions)

